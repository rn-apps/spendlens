"""The reads that are not metrics: listings, one row's detail and period pairs."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Literal

from rn_forge.sqlalchemy.pagination import keyset, next_page_token
from rn_forge.web import Cursor, OrderField
from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.filters import MetricFilter, apply, date_column
from spendlens_api.analytics.metrics import Summary, summary
from spendlens_api.db.models import (
    Account,
    AuditEvent,
    Category,
    ImportJob,
    Merchant,
    Person,
    RawTransaction,
    SourceFile,
    Statement,
    Transaction,
    TransferLink,
)

__all__ = [
    "AccountRow",
    "ImportJobPage",
    "ImportJobRow",
    "LinkedTransfer",
    "PersonRow",
    "ProvenanceRow",
    "Sort",
    "TransactionDetail",
    "TransactionPage",
    "TransactionRow",
    "TransactionSearch",
    "accounts",
    "all_transactions",
    "import_jobs",
    "mask_digit_runs",
    "members",
    "period_summaries",
    "transaction_detail",
    "transactions",
]

Sort = Literal["date", "amount"]

# Newest first; most spent first, as money out is negative.
_ORDER: dict[Sort, OrderField] = {
    "date": OrderField("date", descending=True),
    "amount": OrderField("amount"),
}
# Six or more digits together, or a card number printed in groups. A date such
# as 2026-01-01 and an amount such as 1234.56 are neither.
_DIGIT_RUN = re.compile(
    r"\d{4}[ -]\d{6}[ -]\d{5}|\d{4}(?:[ -]\d{4}){2,3}(?:[ -]\d{1,3})?|\d{6,}"
)


@dataclass(frozen=True)
class AccountRow:
    """One account with its owner and what has been imported into it."""

    id: int
    name: str
    institution: str
    account_type: str
    last4: str
    currency: str
    owner_person_id: int
    owner: str
    statement_count: int
    last_imported_on: date | None


@dataclass(frozen=True)
class PersonRow:
    """One household member."""

    id: int
    name: str


@dataclass(frozen=True)
class ImportJobRow:
    """One import job with its file's and account's names."""

    id: int
    file_name: str
    account_id: int
    account_name: str
    source_format: str
    status: str
    rows_read: int
    rows_new: int
    rows_matched: int
    rows_duplicate: int
    rows_skipped: int
    started_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True)
class ImportJobPage:
    """One page of import jobs."""

    items: list[ImportJobRow]
    next_page_token: str | None


@dataclass(frozen=True)
class TransactionSearch:
    """Which transactions to list and in what order.

    ``text`` is looked for, ignoring case, in the description, the merchant and
    the note. An empty set does not filter. No status is left out by default.
    """

    filter: MetricFilter
    text: str | None = None
    statuses: frozenset[str] = frozenset()
    ids: frozenset[int] = frozenset()
    sort: Sort = "date"


@dataclass(frozen=True)
class TransactionRow:
    """One transaction with the names it refers to."""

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


@dataclass(frozen=True)
class TransactionPage:
    """One page, with the count and signed sum of the whole search."""

    items: list[TransactionRow]
    next_page_token: str | None
    total_count: int
    sum_minor: int


@dataclass(frozen=True)
class ProvenanceRow:
    """A transaction's row in one file, long digit runs masked."""

    file_name: str
    import_job_id: int
    source_format: str
    row_ref: str
    columns: dict[str, Any]


@dataclass(frozen=True)
class LinkedTransfer:
    """The other side of a transfer and how it was matched."""

    match_method: str
    transaction: TransactionRow


@dataclass(frozen=True)
class TransactionDetail:
    """One transaction with its sources, transfer and audit history."""

    transaction: TransactionRow
    provenance: list[ProvenanceRow]
    transfer: LinkedTransfer | None
    history: Sequence[AuditEvent]


def mask_digit_runs(text: str) -> str:
    """Hide all but the last four digits of anything like an account number."""
    return _DIGIT_RUN.sub(
        lambda found: "****" + re.sub(r"\D", "", found.group())[-4:], text
    )


async def accounts(session: AsyncSession, household_id: int) -> list[AccountRow]:
    """Return the household's accounts, in id order."""
    statements = (
        select(func.count())
        .where(
            Statement.household_id == household_id,
            Statement.account_id == Account.id,
        )
        .scalar_subquery()
    )
    imported = (
        select(func.max(ImportJob.finished_at))
        .where(
            ImportJob.household_id == household_id,
            ImportJob.account_id == Account.id,
            ImportJob.status == "succeeded",
        )
        .scalar_subquery()
    )
    statement = (
        select(
            Account.id,
            Account.display_name,
            Account.institution,
            Account.account_type,
            Account.last4,
            Account.currency,
            Account.owner_person_id,
            Person.display_name,
            statements,
            imported,
        )
        .join(Person, Person.id == Account.owner_person_id)
        .where(Account.household_id == household_id)
        .order_by(Account.id)
    )
    return [
        AccountRow(
            account_id,
            name,
            institution,
            account_type,
            last4,
            currency,
            owner_id,
            owner,
            count,
            None if last is None else last.date(),
        )
        for (
            account_id,
            name,
            institution,
            account_type,
            last4,
            currency,
            owner_id,
            owner,
            count,
            last,
        ) in (await session.execute(statement)).tuples()
    ]


async def members(session: AsyncSession, household_id: int) -> list[PersonRow]:
    """Return the household's members, in id order."""
    statement = (
        select(Person.id, Person.display_name)
        .where(Person.household_id == household_id, Person.kind == "member")
        .order_by(Person.id)
    )
    return [PersonRow(*row) for row in (await session.execute(statement)).tuples()]


async def import_jobs(
    session: AsyncSession, household_id: int, size: int, cursor: Cursor | None
) -> ImportJobPage:
    """Return one page of the household's import jobs, newest first.

    Raises:
        InvalidCursor: the cursor is not one of this listing's.
    """
    terms = (OrderField("startedAt", descending=True),)
    unselected: Select[*tuple[Any, ...]] = select()
    statement = (
        unselected.add_columns(
            ImportJob.id,
            SourceFile.original_filename,
            ImportJob.account_id,
            Account.display_name,
            ImportJob.source_format,
            ImportJob.status,
            ImportJob.rows_read,
            ImportJob.rows_new,
            ImportJob.rows_matched,
            ImportJob.rows_duplicate,
            ImportJob.rows_skipped,
            ImportJob.started_at,
            ImportJob.finished_at,
        )
        .join(SourceFile, SourceFile.id == ImportJob.source_file_id)
        .join(Account, Account.id == ImportJob.account_id)
        .where(ImportJob.household_id == household_id)
    )
    statement = keyset(
        statement,
        columns={"startedAt": ImportJob.started_at.expression},
        terms=terms,
        cursor=cursor,
        id_column=ImportJob.id.expression,
    )
    found = [
        ImportJobRow(*row)
        for row in (await session.execute(statement.limit(size + 1))).tuples()
    ]
    items = found[:size]
    token = (
        next_page_token([items[-1].started_at], items[-1].id, terms)
        if len(found) > size
        else None
    )
    return ImportJobPage(items, token)


def _matching[*Ts](statement: Select[*Ts], search: TransactionSearch) -> Select[*Ts]:
    """Restrict *statement*, over ``Transaction`` joined to ``Merchant``."""
    conditions: list[ColumnElement[bool]] = []
    if search.text:
        escaped = re.sub(r"([\\%_])", r"\\\1", search.text)
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                *(
                    column.ilike(pattern, escape="\\")
                    for column in (
                        Transaction.description,
                        Transaction.merchant,
                        Merchant.canonical_name,
                        Transaction.note,
                    )
                )
            )
        )
    if search.statuses:
        conditions.append(Transaction.status.in_(search.statuses))
    if search.ids:
        conditions.append(Transaction.id.in_(search.ids))
    return apply(statement, search.filter).where(*conditions)


async def _rows(
    session: AsyncSession,
    search: TransactionSearch,
    *,
    cursor: Cursor | None = None,
    limit: int | None = None,
) -> list[TransactionRow]:
    on = date_column(search.filter.date_basis)
    unselected: Select[*tuple[Any, ...]] = select()
    statement = (
        unselected.add_columns(
            Transaction.id,
            on,
            Transaction.posting_date,
            Transaction.txn_date,
            Transaction.amount_minor,
            Transaction.currency,
            Transaction.transaction_type,
            Transaction.status,
            Transaction.description,
            Transaction.note,
            Account.id,
            Account.display_name,
            Transaction.merchant_id,
            func.coalesce(Merchant.canonical_name, Transaction.merchant),
            Transaction.category_id,
            Category.name,
            Transaction.category_source,
        )
        .join(Account, Account.id == Transaction.account_id)
        .outerjoin(Merchant, Merchant.id == Transaction.merchant_id)
        .outerjoin(Category, Category.id == Transaction.category_id)
    )
    statement = keyset(
        _matching(statement, search),
        columns={"date": on, "amount": Transaction.amount_minor.expression},
        terms=(_ORDER[search.sort],),
        cursor=cursor,
        id_column=Transaction.id.expression,
    )
    return [
        TransactionRow(*row) for row in await session.execute(statement.limit(limit))
    ]


async def transactions(
    session: AsyncSession,
    search: TransactionSearch,
    size: int,
    cursor: Cursor | None,
) -> TransactionPage:
    """Return one page of a search.

    Raises:
        InvalidCursor: the cursor was issued for another sort.
    """
    found = await _rows(session, search, cursor=cursor, limit=size + 1)
    items = found[:size]
    token = None
    if len(found) > size:
        last = items[-1]
        value = last.date if search.sort == "date" else last.amount_minor
        token = next_page_token([value], last.id, (_ORDER[search.sort],))
    totals = select(
        func.count(), func.coalesce(func.sum(Transaction.amount_minor), 0)
    ).outerjoin_from(Transaction, Merchant, Merchant.id == Transaction.merchant_id)
    count, total = (await session.execute(_matching(totals, search))).one()
    return TransactionPage(items, token, count, int(total))


async def all_transactions(
    session: AsyncSession, search: TransactionSearch
) -> list[TransactionRow]:
    """Return every row of a search, in its order."""
    return await _rows(session, search)


async def transaction_detail(
    session: AsyncSession, household_id: int, transaction_id: int
) -> TransactionDetail | None:
    """Return one transaction's detail, or ``None`` if the household has none."""
    search = TransactionSearch(
        MetricFilter(household_id=household_id), ids=frozenset({transaction_id})
    )
    found = await _rows(session, search)
    if not found:
        return None
    sources = (
        select(
            SourceFile.original_filename,
            RawTransaction.import_job_id,
            RawTransaction.source_format,
            RawTransaction.row_ref,
            RawTransaction.columns,
        )
        .join(ImportJob, ImportJob.id == RawTransaction.import_job_id)
        .join(SourceFile, SourceFile.id == ImportJob.source_file_id)
        .where(
            RawTransaction.household_id == household_id,
            RawTransaction.transaction_id == transaction_id,
        )
        .order_by(RawTransaction.id)
    )
    provenance = [
        ProvenanceRow(
            name,
            job_id,
            source_format,
            row_ref,
            {
                key: mask_digit_runs(value) if isinstance(value, str) else value
                for key, value in columns.items()
            },
        )
        for name, job_id, source_format, row_ref, columns in (
            await session.execute(sources)
        ).tuples()
    ]
    link = await session.scalar(
        select(TransferLink).where(
            TransferLink.household_id == household_id,
            or_(
                TransferLink.outflow_txn_id == transaction_id,
                TransferLink.inflow_txn_id == transaction_id,
            ),
        )
    )
    changed = and_(
        AuditEvent.entity_type == "transaction",
        AuditEvent.entity_id == transaction_id,
    )
    transfer = None
    if link is not None:
        other_id = (
            link.inflow_txn_id
            if link.outflow_txn_id == transaction_id
            else link.outflow_txn_id
        )
        (other,) = await _rows(session, replace(search, ids=frozenset({other_id})))
        transfer = LinkedTransfer(link.match_method, other)
        changed = or_(
            changed,
            and_(
                AuditEvent.entity_type == "transfer_link",
                AuditEvent.entity_id == link.id,
            ),
        )
    history = await session.scalars(
        select(AuditEvent)
        .where(AuditEvent.household_id == household_id, changed)
        .order_by(AuditEvent.occurred_at, AuditEvent.id)
    )
    return TransactionDetail(found[0], provenance, transfer, history.all())


def _previous(filter: MetricFilter) -> MetricFilter | None:
    """The same-length period before *filter*'s, or ``None`` for an open one."""
    if filter.date_from is None or filter.date_to is None:
        return None
    end = filter.date_from - timedelta(days=1)
    start = end - (filter.date_to - filter.date_from)
    return replace(filter, date_from=start, date_to=end)


async def period_summaries(
    session: AsyncSession, filter: MetricFilter
) -> tuple[Summary, Summary | None]:
    """Return the metrics of *filter* and of the same-length period before it."""
    before = _previous(filter)
    current = await summary(session, filter)
    return current, None if before is None else await summary(session, before)
