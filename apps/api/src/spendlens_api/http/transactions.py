"""The transaction list, one transaction's detail and the CSV export."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from rn_forge.fastapi import page_params
from rn_forge.web import Cursor, NotFound
from rn_forge.web.models import WireModel

from spendlens_api.http.dependencies import CurrentHousehold, Filter, Id, Session
from spendlens_api.ledger import queries
from spendlens_api.money import from_minor

__all__ = ["router"]

router = APIRouter(prefix="/v1/transactions", tags=["transactions"])

PAGE = page_params(cap=200, default=50)


class Transaction(WireModel):
    """One ledger row. ``date`` is on the filter's date basis."""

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


class TransactionDetail(WireModel):
    """One transaction with where it came from and what changed it."""

    currency: str
    transaction: Transaction
    provenance: list[Provenance]
    transfer: Transfer | None
    history: list[AuditEvent]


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


def _csv(rows: Iterable[queries.TransactionRow]) -> str:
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
            "Type",
            "Status",
            "Amount",
            "Currency",
            "Note",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row.date.isoformat(),
                _text(row.account_name),
                _text(row.merchant_name),
                _text(row.description),
                _text(row.category_name),
                _text(row.category_source),
                row.transaction_type,
                row.status,
                from_minor(row.amount_minor, row.currency),
                row.currency,
                _text(row.note),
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
    """Download every row of a filter as CSV."""
    rows = await queries.all_transactions(session, search)
    return Response(
        _csv(rows),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="transactions.csv"'},
    )


@router.get("/{transaction_id}", operation_id="getTransaction")
async def get_transaction(
    transaction_id: Id, household: CurrentHousehold, session: Session
) -> TransactionDetail:
    """Return one transaction with its provenance, transfer and history."""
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
    )
