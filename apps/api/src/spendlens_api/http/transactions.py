"""The transaction list, detail, CSV export and the changes to one row."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field, StringConstraints, model_validator
from rn_forge.fastapi import page_params
from rn_forge.web import Cursor, NotFound
from rn_forge.web.models import WireModel

from spendlens_api.http.dependencies import CurrentHousehold, Filter, Id, Session
from spendlens_api.ledger import queries
from spendlens_api.ledger.corrections import (
    Correction,
    Part,
    accept_transaction,
    correct_transaction,
    discard_transaction,
    split_transaction,
)
from spendlens_api.money import from_minor

__all__ = ["Transaction", "router"]

router = APIRouter(prefix="/v1/transactions", tags=["transactions"])

PAGE = page_params(cap=200, default=50)


class TransactionTag(WireModel):
    """One tag of a transaction or of a part."""

    id: int
    name: str


class Transaction(WireModel):
    """One ledger row. ``date`` is on the filter's date basis.

    ``matchingMinor`` is the sum of its parts that match the filter's category,
    person and tags, and ``amountMinor`` the whole amount. ``tags`` are the
    transaction's own, without its parts'.
    """

    id: int
    date: date
    posting_date: date | None
    txn_date: date | None
    amount_minor: int
    currency: str
    transaction_type: str
    status: str
    description: str
    note: str | None
    account_id: int
    account_name: str
    merchant_id: int | None
    merchant_name: str | None
    category_id: int | None
    category_name: str | None
    category_source: str | None
    is_split: bool
    matching_minor: int
    tags: list[TransactionTag]


class TransactionPage(WireModel):
    """One page, with the count and signed sum of the whole filter."""

    currency: str
    items: list[Transaction]
    next_page_token: str | None
    total_count: int
    sum_minor: int


class Provenance(WireModel):
    """A row as one file printed it, long digit runs masked."""

    file_name: str
    import_job_id: int
    source_format: str
    row_ref: str
    columns: dict[str, Any]


class Transfer(WireModel):
    """The other side of a transfer."""

    match_method: str
    transaction: Transaction


class AuditEvent(WireModel):
    """Who changed what, and why."""

    actor: str
    entity_type: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    reason: str | None
    occurred_at: datetime


class Allocation(WireModel):
    """One part of a split. ``personName`` is the account owner's without one."""

    id: int
    amount_minor: int
    category_id: int
    category_name: str
    person_id: int | None
    person_name: str
    memo: str | None
    tags: list[TransactionTag]


class TransactionDetail(WireModel):
    """One transaction with where it came from and what changed it."""

    currency: str
    transaction: Transaction
    provenance: list[Provenance]
    transfer: Transfer | None
    history: list[AuditEvent]
    allocations: list[Allocation]


TransactionType = Literal[
    "purchase",
    "refund",
    "fee",
    "interest",
    "cash_advance",
    "card_payment",
    "transfer",
    "income",
    "adjustment",
    "other",
]


class TransactionPatch(WireModel):
    """What to change. A field that is left out stays as it is.

    A null or blank ``note`` clears it. ``applyTo: merchant`` also makes
    ``categoryId`` the default of the row's merchant. ``tagIds`` replaces the
    row's tags.
    """

    category_id: Id | None = None
    transaction_type: TransactionType | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None
    apply_to: Literal["transaction", "merchant"] = "transaction"
    tag_ids: list[Id] | None = None

    @model_validator(mode="after")
    def _complete(self) -> Self:
        for name in ("category_id", "transaction_type", "tag_ids"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("a category, type or tag list cannot be null")
        if self.apply_to == "merchant" and self.category_id is None:
            raise ValueError("applyTo merchant needs a categoryId")
        return self


# What the amount column holds.
_AmountMinor = Annotated[int, Field(strict=True, ge=-(2**63), le=2**63 - 1)]


class AllocationInput(WireModel):
    """One part to store. The amount has the transaction's sign.

    ``tagIds`` are the part's own tags; left out, it has none.
    """

    amount_minor: _AmountMinor
    category_id: Id
    person_id: Id | None = None
    memo: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None
    tag_ids: list[Id] = Field(default_factory=list[int])


class TransactionSplit(WireModel):
    """All the parts of a transaction. An empty list removes the split."""

    allocations: list[AllocationInput]


class CorrectedTransaction(WireModel):
    """The row as it now is, and how many other rows changed category."""

    transaction: Transaction
    reclassified: int


def _search(
    criteria: Filter,
    q: Annotated[str | None, Query()] = None,
    transaction_type: Annotated[list[str] | None, Query(alias="type")] = None,
    status: Annotated[list[str] | None, Query()] = None,
    uncategorized: Annotated[bool, Query()] = False,
    ids: Annotated[list[Id] | None, Query()] = None,
    sort: Annotated[
        queries.Sort,
        Query(description="`date`: newest first. `amount`: most spent first."),
    ] = "date",
) -> queries.TransactionSearch:
    return queries.TransactionSearch(
        filter=replace(
            criteria,
            transaction_types=frozenset(transaction_type or ()),
            uncategorized=uncategorized,
        ),
        text=q,
        statuses=frozenset(status or ()),
        ids=frozenset(ids or ()),
        sort=sort,
    )


Search = Annotated[queries.TransactionSearch, Depends(_search)]


@router.get("", operation_id="listTransactions")
async def list_transactions(
    household: CurrentHousehold,
    session: Session,
    search: Search,
    page: Annotated[tuple[int, Cursor | None], Depends(PAGE)],
) -> TransactionPage:
    """List the transactions of a filter."""
    size, cursor = page
    found = await queries.transactions(session, search, size, cursor)
    return TransactionPage(
        currency=household.home_currency,
        items=[Transaction.model_validate(row) for row in found.items],
        next_page_token=found.next_page_token,
        total_count=found.total_count,
        sum_minor=found.sum_minor,
    )


def _text(value: str | None) -> str:
    """A text cell that no spreadsheet reads as a formula."""
    if value is None:
        return ""
    return f"'{value}" if value.startswith(("=", "+", "-", "@")) else value


def _csv(lines: Iterable[queries.TransactionLine]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Date",
            "Account",
            "Merchant",
            "Description",
            "Category",
            "Category source",
            "Person",
            "Type",
            "Status",
            "Amount",
            "Currency",
            "Note",
            "Memo",
            "Transaction id",
            "Tags",
        ]
    )
    for line in lines:
        row = line.transaction
        writer.writerow(
            [
                row.date.isoformat(),
                _text(row.account_name),
                _text(row.merchant_name),
                _text(row.description),
                _text(line.category_name),
                _text(line.category_source),
                _text(line.person_name),
                row.transaction_type,
                row.status,
                from_minor(line.amount_minor, row.currency),
                row.currency,
                _text(row.note),
                _text(line.memo),
                row.id,
                _text("; ".join(line.tags)),
            ]
        )
    return output.getvalue()


@router.get(
    "/export.csv",
    operation_id="exportTransactions",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
async def export_transactions(session: Session, search: Search) -> Response:
    """Download every row of a filter as CSV, one row per matching part."""
    lines = await queries.all_transactions(session, search)
    return Response(
        _csv(lines),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="transactions.csv"'},
    )


@router.get("/{transaction_id}", operation_id="getTransaction")
async def get_transaction(
    transaction_id: Id, household: CurrentHousehold, session: Session
) -> TransactionDetail:
    """Return one transaction with its provenance, transfer, history and parts."""
    return await _detail(session, household, transaction_id)


async def _detail(
    session: Session, household: CurrentHousehold, transaction_id: int
) -> TransactionDetail:
    found = await queries.transaction_detail(session, household.id, transaction_id)
    if found is None:
        raise NotFound(f"no transaction has id {transaction_id}")
    return TransactionDetail(
        currency=household.home_currency,
        transaction=Transaction.model_validate(found.transaction),
        provenance=[Provenance.model_validate(row) for row in found.provenance],
        transfer=None
        if found.transfer is None
        else Transfer.model_validate(found.transfer),
        history=[AuditEvent.model_validate(row) for row in found.history],
        allocations=[Allocation.model_validate(row) for row in found.allocations],
    )


async def _row(session: Session, household_id: int, transaction_id: int) -> Transaction:
    found = await queries.transaction_detail(session, household_id, transaction_id)
    if found is None:
        raise NotFound(f"no transaction has id {transaction_id}")
    return Transaction.model_validate(found.transaction)


@router.patch("/{transaction_id}", operation_id="updateTransaction")
async def update_transaction(
    transaction_id: Id,
    patch: TransactionPatch,
    household: CurrentHousehold,
    session: Session,
) -> CorrectedTransaction:
    """Set the category, type, note or tags of one transaction."""
    reclassified = await correct_transaction(
        session,
        household.id,
        transaction_id,
        Correction(
            category_id=patch.category_id,
            transaction_type=patch.transaction_type,
            note=patch.note or None,
            set_note="note" in patch.model_fields_set,
            apply_to_merchant=patch.apply_to == "merchant",
            tag_ids=None if patch.tag_ids is None else frozenset(patch.tag_ids),
        ),
    )
    return CorrectedTransaction(
        transaction=await _row(session, household.id, transaction_id),
        reclassified=reclassified,
    )


@router.put("/{transaction_id}/allocations", operation_id="splitTransaction")
async def split(
    transaction_id: Id,
    body: TransactionSplit,
    household: CurrentHousehold,
    session: Session,
) -> TransactionDetail:
    """Replace the parts of a split transaction."""
    await split_transaction(
        session,
        household.id,
        transaction_id,
        [
            Part(
                part.amount_minor,
                part.category_id,
                part.person_id,
                part.memo or None,
                frozenset(part.tag_ids),
            )
            for part in body.allocations
        ],
    )
    return await _detail(session, household, transaction_id)


@router.post("/{transaction_id}/accept", operation_id="acceptTransaction")
async def accept(
    transaction_id: Id, household: CurrentHousehold, session: Session
) -> Transaction:
    """Post a row held for review."""
    await accept_transaction(session, household.id, transaction_id)
    return await _row(session, household.id, transaction_id)


@router.post(
    "/{transaction_id}/discard",
    operation_id="discardTransaction",
    status_code=204,
    response_class=Response,
)
async def discard(
    transaction_id: Id, household: CurrentHousehold, session: Session
) -> None:
    """Remove a row held for review as a duplicate."""
    await discard_transaction(session, household.id, transaction_id)
