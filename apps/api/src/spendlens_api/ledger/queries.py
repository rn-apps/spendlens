"""The reads that are not metrics: listings, one row's detail and period pairs."""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Literal

from rn_forge.sqlalchemy.pagination import keyset, next_page_token
from rn_forge.web import Cursor, OrderField
from sqlalchemy import (
    ColumnElement,
    ScalarSelect,
    Select,
    and_,
    exists,
    func,
    literal_column,
    or_,
    select,
    union,
)
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from spendlens_api.analytics.filters import (
    LINE_AMOUNT,
    LINE_CATEGORY_ID,
    LINE_CATEGORY_SOURCE,
    LINE_PERSON_ID,
    MetricFilter,
    apply,
    date_column,
    matching_amount,
    with_lines,
)
from spendlens_api.analytics.metrics import (
    Measure,
    Summary,
    TrendDimension,
    breakdown,
    daily_net_spend,
    summary,
)
from spendlens_api.db.models import (
    Account,
    AllocationTag,
    AuditEvent,
    Category,
    ClassificationRule,
    ImportJob,
    Merchant,
    Person,
    RawTransaction,
    ReconciliationException,
    SourceFile,
    Statement,
    Tag,
    Transaction,
    TransactionAllocation,
    TransactionTag,
    TransferLink,
)
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.classify import CLASSIFIABLE_TYPES
from spendlens_api.ledger.reconcile import State, open_exceptions, statement_states
from spendlens_api.ledger.review import ReviewKind
from spendlens_api.ledger.transfers import transfer_review_items

__all__ = [
    "AccountCoverage",
    "AccountRow",
    "AllocationRow",
    "CategoryRow",
    "Change",
    "Changes",
    "CoverageMonth",
    "ExceptionRow",
    "ImportJobPage",
    "ImportJobRow",
    "LinkedTransfer",
    "MerchantRow",
    "Pace",
    "PacePoint",
    "PersonRow",
    "PreviousSummary",
    "ProvenanceRow",
    "ReviewQueue",
    "ReviewQueueItem",
    "RowTag",
    "Sort",
    "StatementRow",
    "TagRow",
    "TransactionDetail",
    "TransactionLine",
    "TransactionPage",
    "TransactionRow",
    "TransactionSearch",
    "accounts",
    "all_transactions",
    "categories",
    "import_jobs",
    "mask_digit_runs",
    "members",
    "merchant_names",
    "merchants",
    "pace",
    "period_changes",
    "period_summaries",
    "previous_period",
    "review_queue",
    "rules",
    "statement_coverage",
    "statements",
    "tags",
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

    ``text`` is looked for, ignoring case, in the description, the merchant, the
    note and the memos of the parts. An empty set does not filter. No status is
    left out by default. Sorting by amount uses the matching amount.
    """

    filter: MetricFilter
    text: str | None = None
    statuses: frozenset[str] = frozenset()
    ids: frozenset[int] = frozenset()
    sort: Sort = "date"


@dataclass(frozen=True)
class RowTag:
    """One tag of a transaction or of a part."""

    id: int
    name: str


@dataclass(frozen=True)
class TagRow:
    """One tag and how many transactions of any status have it, on any part."""

    id: int
    name: str
    slug: str
    transaction_count: int


@dataclass(frozen=True)
class TransactionRow:
    """One transaction with the names it refers to.

    ``matching_minor`` is the sum of its lines that match the filter's category,
    ``uncategorized``, person and tags; ``amount_minor`` is the whole amount.
    ``tags`` are the transaction's own, without its parts'.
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
    tags: tuple[RowTag, ...]


@dataclass(frozen=True)
class TransactionLine:
    """One spend line of a listed transaction.

    A line is one part of a split transaction, or a transaction without parts.
    The amount, category, person and tags are the line's; its tags are the
    transaction's and the part's, each once.
    """

    transaction: TransactionRow
    amount_minor: int
    category_name: str | None
    category_source: str | None
    person_name: str
    memo: str | None
    tags: tuple[str, ...]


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
class AllocationRow:
    """One part of a split transaction.

    ``person_id`` is as stored; ``person_name`` names that person, or the
    account's owner when there is none.
    """

    id: int
    amount_minor: int
    category_id: int
    category_name: str
    person_id: int | None
    person_name: str
    memo: str | None
    tags: tuple[RowTag, ...]


@dataclass(frozen=True)
class TransactionDetail:
    """One transaction with its sources, transfer and audit history."""

    transaction: TransactionRow
    provenance: list[ProvenanceRow]
    transfer: LinkedTransfer | None
    history: Sequence[AuditEvent]
    allocations: list[AllocationRow]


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


def _like(text: str) -> str:
    """A pattern finding *text* itself, with ``\\`` as its escape."""
    escaped = re.sub(r"([\\%_])", r"\\\1", text)
    return f"%{escaped}%"


def _matching[*Ts](
    statement: Select[*Ts], search: TransactionSearch, *, lines: bool = False
) -> Select[*Ts]:
    """Restrict *statement*, over ``Transaction`` joined to ``Merchant``.

    ``lines`` is as in `apply`.
    """
    conditions: list[ColumnElement[bool]] = []
    if search.text:
        pattern = _like(search.text)
        part = aliased(TransactionAllocation)
        # Its own alias, so that a hit never narrows the joined lines.
        noted = (
            select(part.transaction_id)
            .where(
                part.household_id == search.filter.household_id,
                part.memo.ilike(pattern, escape="\\"),
            )
            .correlate(None)
        )
        conditions.append(
            or_(
                Transaction.id.in_(noted),
                *(
                    column.ilike(pattern, escape="\\")
                    for column in (
                        Transaction.description,
                        Transaction.merchant,
                        Merchant.canonical_name,
                        Transaction.note,
                    )
                ),
            )
        )
    if search.statuses:
        conditions.append(Transaction.status.in_(search.statuses))
    if search.ids:
        conditions.append(Transaction.id.in_(search.ids))
    return apply(statement, search.filter, lines=lines).where(*conditions)


def _tags_as_json(
    condition: ColumnElement[bool], *correlated: Any
) -> ScalarSelect[Any]:
    """The tags that meet *condition*, by name, as a list of ids and names."""
    return (
        select(
            func.jsonb_agg(
                aggregate_order_by(
                    func.jsonb_build_object(
                        literal_column("'id'"),
                        Tag.id,
                        literal_column("'name'"),
                        Tag.name,
                    ),
                    func.lower(Tag.name),
                    Tag.id,
                )
            )
        )
        .where(condition)
        .correlate(*correlated)
        .scalar_subquery()
    )


def _row_tags(found: list[dict[str, Any]] | None) -> tuple[RowTag, ...]:
    return tuple(RowTag(**tag) for tag in found or ())


def _part_tag_ids(household_id: int) -> Select[int]:
    """The tags of the statement's part, correlated to it."""
    return (
        select(AllocationTag.tag_id)
        .where(
            AllocationTag.household_id == household_id,
            AllocationTag.allocation_id == TransactionAllocation.id,
        )
        .correlate(TransactionAllocation)
    )


async def _rows(
    session: AsyncSession,
    search: TransactionSearch,
    *,
    cursor: Cursor | None = None,
    limit: int | None = None,
) -> list[TransactionRow]:
    on = date_column(search.filter.date_basis)
    # One subquery of the statement, so a row's tags cost no query of their own.
    tagged = _tags_as_json(
        Tag.id.in_(
            select(TransactionTag.tag_id)
            .where(
                TransactionTag.household_id == search.filter.household_id,
                TransactionTag.transaction_id == Transaction.id,
            )
            .correlate(Transaction)
        ),
        Transaction,
    )
    split = exists().where(
        TransactionAllocation.household_id == search.filter.household_id,
        TransactionAllocation.transaction_id == Transaction.id,
    )
    matched = matching_amount(search.filter)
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
            split,
            matched,
            tagged,
        )
        .join(Account, Account.id == Transaction.account_id)
        .outerjoin(Merchant, Merchant.id == Transaction.merchant_id)
        .outerjoin(Category, Category.id == Transaction.category_id)
    )
    statement = keyset(
        _matching(statement, search),
        columns={"date": on, "amount": matched},
        terms=(_ORDER[search.sort],),
        cursor=cursor,
        id_column=Transaction.id.expression,
    )
    return [
        TransactionRow(*values, tags=_row_tags(found))
        for *values, found in await session.execute(statement.limit(limit))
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
        value = last.date if search.sort == "date" else last.matching_minor
        token = next_page_token([value], last.id, (_ORDER[search.sort],))
    totals = select(
        func.count(), func.coalesce(func.sum(matching_amount(search.filter)), 0)
    ).outerjoin_from(Transaction, Merchant, Merchant.id == Transaction.merchant_id)
    count, total = (await session.execute(_matching(totals, search))).one()
    return TransactionPage(items, token, count, int(total))


async def all_transactions(
    session: AsyncSession, search: TransactionSearch
) -> list[TransactionLine]:
    """Return every matching line of a search.

    Transactions are in the search's order, and the lines of one stay together,
    in the order of its parts.
    """
    found = await _rows(session, search)
    household_id = search.filter.household_id
    # A tag on both the transaction and the part is found once.
    tagged = _tags_as_json(
        or_(
            Tag.id.in_(
                select(TransactionTag.tag_id)
                .where(
                    TransactionTag.household_id == household_id,
                    TransactionTag.transaction_id == Transaction.id,
                )
                .correlate(Transaction)
            ),
            Tag.id.in_(_part_tag_ids(household_id)),
        ),
        Transaction,
        TransactionAllocation,
    )
    unselected: Select[*tuple[Any, ...]] = select()
    statement = with_lines(
        unselected.add_columns(
            Transaction.id,
            LINE_AMOUNT,
            Category.name,
            LINE_CATEGORY_SOURCE,
            Person.display_name,
            TransactionAllocation.memo,
            tagged,
        )
        .join(Account, Account.id == Transaction.account_id)
        .outerjoin(Merchant, Merchant.id == Transaction.merchant_id),
        household_id,
    )
    statement = (
        statement.outerjoin(Category, Category.id == LINE_CATEGORY_ID)
        .join(Person, Person.id == LINE_PERSON_ID)
        .order_by(TransactionAllocation.id)
    )
    lines: dict[int, list[tuple[Any, ...]]] = {}
    for transaction_id, *values, tags in await session.execute(
        _matching(statement, search, lines=True)
    ):
        names = tuple(tag.name for tag in _row_tags(tags))
        lines.setdefault(transaction_id, []).append((*values, names))
    return [TransactionLine(row, *values) for row in found for values in lines[row.id]]


async def _allocations(
    session: AsyncSession, household_id: int, transaction_id: int
) -> list[AllocationRow]:
    """The parts of a transaction, in the order they were sent."""
    owner, person = aliased(Person), aliased(Person)
    unselected: Select[*tuple[Any, ...]] = select()
    statement = (
        unselected.add_columns(
            TransactionAllocation.id,
            TransactionAllocation.amount_minor,
            TransactionAllocation.category_id,
            Category.name,
            TransactionAllocation.person_id,
            func.coalesce(person.display_name, owner.display_name),
            TransactionAllocation.memo,
            _tags_as_json(
                Tag.id.in_(_part_tag_ids(household_id)), TransactionAllocation
            ),
        )
        .join(Transaction, Transaction.id == TransactionAllocation.transaction_id)
        .join(Account, Account.id == Transaction.account_id)
        .join(owner, owner.id == Account.owner_person_id)
        .join(Category, Category.id == TransactionAllocation.category_id)
        .outerjoin(person, person.id == TransactionAllocation.person_id)
        .where(
            TransactionAllocation.household_id == household_id,
            TransactionAllocation.transaction_id == transaction_id,
        )
        .order_by(TransactionAllocation.id)
    )
    return [
        AllocationRow(*values, tags=_row_tags(found))
        for *values, found in await session.execute(statement)
    ]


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
    return TransactionDetail(
        found[0],
        provenance,
        transfer,
        history.all(),
        await _allocations(session, household_id, transaction_id),
    )


def _month_end(day: date) -> date:
    return day.replace(day=monthrange(day.year, day.month)[1])


def _months_before(day: date, months: int) -> date:
    """The first day of the month *months* before *day*'s."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, 1)


def previous_period(filter: MetricFilter) -> MetricFilter | None:
    """Return *filter* moved to the period it is compared with.

    A period from the first of a month is moved back by the number of calendar
    months it touches, and one that ends on a month's last day still does. Any
    other closed range is compared with as many days immediately before it. An
    open range has no previous period.
    """
    first, last = filter.date_from, filter.date_to
    if first is None or last is None:
        return None
    if first.day == 1:
        months = (last.year - first.year) * 12 + last.month - first.month + 1
        start = _months_before(first, months)
        end = _month_end(_months_before(last, months))
        if last != _month_end(last):
            end = end.replace(day=min(last.day, end.day))
    else:
        end = first - timedelta(days=1)
        start = end - (last - first)
    return replace(filter, date_from=start, date_to=end)


@dataclass(frozen=True)
class PreviousSummary:
    """The metrics of a previous period, with its first and last day."""

    date_from: date
    date_to: date
    summary: Summary


async def period_summaries(
    session: AsyncSession, filter: MetricFilter
) -> tuple[Summary, PreviousSummary | None]:
    """Return the metrics of *filter* and of its previous period."""
    before = previous_period(filter)
    current = await summary(session, filter)
    if before is None or before.date_from is None or before.date_to is None:
        return current, None
    return current, PreviousSummary(
        before.date_from, before.date_to, await summary(session, before)
    )


@dataclass(frozen=True)
class PacePoint:
    """The net spend of a period up to the end of one of its days."""

    date: date
    amount_minor: int


@dataclass(frozen=True)
class Pace:
    """A period's cumulative net spend by day, and the previous period's.

    ``previous`` is ``None`` when there is no previous period.
    """

    current: list[PacePoint]
    previous: list[PacePoint] | None


def _cumulative(spent: dict[date, int], first: date, last: date) -> list[PacePoint]:
    points: list[PacePoint] = []
    total = 0
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        total += spent.get(day, 0)
        points.append(PacePoint(day, total))
    return points


async def pace(session: AsyncSession, filter: MetricFilter) -> Pace:
    """Return cumulative net spend by day of *filter*'s period and the previous one.

    An open end is the first or the last day with a row that counts in net
    spend; without such a row ``current`` is empty. The previous series of a
    period that starts on the first of a month and ends in that month runs to
    the end of its own month.
    """
    spent = await daily_net_spend(session, filter)
    first = filter.date_from or min(spent, default=None)
    last = filter.date_to or max(spent, default=None)
    current = [] if first is None or last is None else _cumulative(spent, first, last)
    before = previous_period(filter)
    if before is None or before.date_from is None or before.date_to is None:
        return Pace(current, None)
    start, end = before.date_from, before.date_to
    # A previous period exists, so `first` and `last` are the stated ends.
    if first and last and first.day == 1 and last <= _month_end(first):
        end = _month_end(start)
    earlier = await daily_net_spend(session, replace(before, date_to=end))
    return Pace(current, _cumulative(earlier, start, end))


@dataclass(frozen=True)
class Change:
    """One key's spend in a period and in the previous one.

    ``previous_minor`` and ``difference_minor`` are ``None`` when there is no
    previous period.
    """

    key: int | None
    label: str
    amount_minor: int
    previous_minor: int | None
    difference_minor: int | None


@dataclass(frozen=True)
class Changes:
    """Each key's change, and the keys that moved the total most.

    ``previous_from`` and ``previous_to`` are ``None`` when there is no previous
    period. ``rest_difference_minor`` is the change in the total that is not in
    ``movers``, and ``None`` when no movers were asked for or can be named.
    """

    previous_from: date | None
    previous_to: date | None
    items: list[Change]
    movers: list[Change]
    rest_difference_minor: int | None


def _key_order(change: Change) -> tuple[int, str, bool, int]:
    """Larger current amount first, then by label, then by key with none last."""
    return (-change.amount_minor, change.label, change.key is None, change.key or 0)


async def period_changes(
    session: AsyncSession,
    filter: MetricFilter,
    dimension: TrendDimension,
    measure: Measure,
    *,
    movers: int | None = None,
) -> Changes:
    """Return spend by *dimension* in *filter*'s period and the previous one.

    Every key with a row in either period is in ``items``, with zero for a
    period without one. ``movers`` asks for at most that many keys with the
    largest differences, none of them zero.
    """
    before = previous_period(filter)
    current: dict[int | None, tuple[str, int]] = {}
    previous: dict[int | None, tuple[str, int]] = {}
    for period, amounts in ((filter, current), (before, previous)):
        if period is None:
            continue
        for row in await breakdown(session, period, dimension, measure):
            # Only the `month` dimension has a date as its key.
            key = row.key if isinstance(row.key, int) else None
            amounts[key] = row.label, row.amount_minor

    items: list[Change] = []
    for key, (label, _) in (previous | current).items():
        amount = current[key][1] if key in current else 0
        earlier = None
        if before is not None:
            earlier = previous[key][1] if key in previous else 0
        items.append(
            Change(
                key,
                label,
                amount,
                earlier,
                None if earlier is None else amount - earlier,
            )
        )
    items.sort(key=_key_order)

    moved: list[Change] = []
    rest = None
    if before is not None and movers is not None:
        differences = [(item.difference_minor or 0, item) for item in items]
        # The sort is stable, so ties keep the order of the items.
        ranked = sorted(differences, key=lambda pair: -abs(pair[0]))
        moved = [item for difference, item in ranked if difference][:movers]
        rest = sum(difference for difference, _ in differences) - sum(
            item.difference_minor or 0 for item in moved
        )
    return Changes(
        None if before is None else before.date_from,
        None if before is None else before.date_to,
        items,
        moved,
        rest,
    )


_NEWEST_PER_GROUP = 5


@dataclass(frozen=True)
class CategoryRow:
    """One category and, for a top-level one, its children."""

    id: int
    slug: str
    name: str
    kind: str
    children: list[CategoryRow]


@dataclass(frozen=True)
class MerchantRow:
    """One canonical merchant."""

    id: int
    name: str
    category_id: int | None


@dataclass(frozen=True)
class ExceptionRow:
    """One reconciliation exception with the statement it is about."""

    id: int
    statement_id: int
    account_id: int
    account_name: str
    period_start: date
    period_end: date
    term: str
    expected_minor: int
    actual_minor: int
    status: str
    resolution_note: str | None


@dataclass(frozen=True)
class ReviewQueueItem:
    """One open item and the transactions it names.

    An unclassified item is a merchant's group: it counts and totals every row
    and names only the newest. Only it has a merchant, count and total, and only
    a reconciliation item has an exception.
    """

    key: str
    kind: ReviewKind
    reason: str
    transactions: list[TransactionRow]
    merchant_id: int | None = None
    merchant_name: str | None = None
    row_count: int | None = None
    total_minor: int | None = None
    exception: ExceptionRow | None = None


@dataclass(frozen=True)
class ReviewQueue:
    """The open items, and how many there are of every kind."""

    counts: dict[ReviewKind, int]
    items: list[ReviewQueueItem]


@dataclass(frozen=True)
class StatementRow:
    """One statement with where it stands and its exceptions."""

    id: int
    account_id: int
    account_name: str
    period_start: date
    period_end: date
    state: State
    opening_balance_minor: int | None
    closing_balance_minor: int | None
    exceptions: list[ExceptionRow]


@dataclass(frozen=True)
class CoverageMonth:
    """A month, as ``YYYY-MM``, and whether a statement ends in it."""

    month: str
    covered: bool


@dataclass(frozen=True)
class AccountCoverage:
    """The months of one account's history."""

    account_id: int
    account_name: str
    months: list[CoverageMonth]


async def categories(session: AsyncSession, household_id: int) -> list[CategoryRow]:
    """Return the categories in use as a tree, each level in id order."""
    repository = HouseholdRepository(session, household_id)
    found = [row for row in await repository.list(Category) if not row.archived]
    tree = {
        row.id: CategoryRow(row.id, row.slug, row.name, row.kind, [])
        for row in found
        if row.parent_id is None
    }
    for row in found:
        if row.parent_id in tree:
            tree[row.parent_id].children.append(
                CategoryRow(row.id, row.slug, row.name, row.kind, [])
            )
    return list(tree.values())


async def merchants(
    session: AsyncSession, household_id: int, text: str, limit: int
) -> list[MerchantRow]:
    """Return the merchants whose name holds *text*, ignoring case, by name."""
    statement = (
        select(Merchant.id, Merchant.canonical_name, Merchant.default_category_id)
        .where(
            Merchant.household_id == household_id,
            Merchant.canonical_name.ilike(_like(text), escape="\\"),
        )
        .order_by(Merchant.canonical_name, Merchant.id)
        .limit(limit)
    )
    return [MerchantRow(*row) for row in (await session.execute(statement)).tuples()]


async def merchant_names(
    session: AsyncSession, household_id: int, ids: Collection[int]
) -> dict[int, str]:
    """Return the name of each of the household's merchants among *ids*."""
    if not ids:
        return {}
    statement = select(Merchant.id, Merchant.canonical_name).where(
        Merchant.household_id == household_id, Merchant.id.in_(ids)
    )
    return dict((await session.execute(statement)).tuples().all())


async def rules(
    session: AsyncSession, household_id: int
) -> Sequence[ClassificationRule]:
    """Return the household's rules, the first to apply first."""
    found = await session.scalars(
        select(ClassificationRule)
        .where(ClassificationRule.household_id == household_id)
        .order_by(ClassificationRule.priority, ClassificationRule.id)
    )
    return found.all()


async def _by_id(
    session: AsyncSession, household_id: int, ids: Sequence[int]
) -> list[TransactionRow]:
    """Return the rows with *ids*, in that order."""
    # A search with no id at all would select every row.
    if not ids:
        return []
    search = TransactionSearch(
        MetricFilter(household_id=household_id), ids=frozenset(ids)
    )
    found = {row.id: row for row in await _rows(session, search)}
    return [found[transaction_id] for transaction_id in ids]


async def _unclassified(
    session: AsyncSession, household_id: int, limit: int
) -> tuple[int, list[ReviewQueueItem]]:
    """The rows with no category by merchant, the largest total first."""
    split = exists().where(
        TransactionAllocation.household_id == household_id,
        TransactionAllocation.transaction_id == Transaction.id,
    )
    wanted = and_(
        Transaction.household_id == household_id,
        Transaction.transaction_type.in_(CLASSIFIABLE_TYPES),
        Transaction.category_id.is_(None),
        ~split,
    )
    grouped = (
        select(
            Transaction.merchant_id,
            Merchant.canonical_name,
            func.count(),
            func.sum(Transaction.amount_minor),
        )
        .outerjoin(Merchant, Merchant.id == Transaction.merchant_id)
        .where(wanted)
        .group_by(Transaction.merchant_id, Merchant.canonical_name)
    )
    count = await session.scalar(select(func.count()).select_from(grouped.subquery()))
    groups = (
        await session.execute(
            grouped.order_by(
                func.sum(func.abs(Transaction.amount_minor)).desc(),
                Transaction.merchant_id,
            ).limit(limit)
        )
    ).all()
    ranked = (
        select(
            Transaction.id,
            Transaction.merchant_id,
            func.row_number()
            .over(
                partition_by=Transaction.merchant_id,
                order_by=(Transaction.ledger_date.desc(), Transaction.id.desc()),
            )
            .label("position"),
        )
        .where(wanted)
        .subquery()
    )
    newest: dict[int | None, list[int]] = {}
    for transaction_id, merchant_id in (
        await session.execute(
            select(ranked.c.id, ranked.c.merchant_id)
            .where(ranked.c.position <= _NEWEST_PER_GROUP)
            .order_by(ranked.c.position)
        )
    ).tuples():
        newest.setdefault(merchant_id, []).append(transaction_id)
    rows = {
        row.id: row
        for row in await _by_id(
            session,
            household_id,
            [i for merchant_id, *_ in groups for i in newest[merchant_id]],
        )
    }
    return count or 0, [
        ReviewQueueItem(
            f"unclassified:merchant:{merchant_id or 'none'}",
            "unclassified",
            "no category",
            [rows[i] for i in newest[merchant_id]],
            merchant_id=merchant_id,
            merchant_name=name,
            row_count=row_count,
            total_minor=int(total),
        )
        for merchant_id, name, row_count, total in groups
    ]


async def _collisions(
    session: AsyncSession, household_id: int, limit: int
) -> tuple[int, list[ReviewQueueItem]]:
    """The rows an import held back, newest first."""
    ids = (
        await session.scalars(
            select(Transaction.id)
            .where(
                Transaction.household_id == household_id,
                Transaction.status == "review",
            )
            .order_by(Transaction.ledger_date.desc(), Transaction.id.desc())
        )
    ).all()
    return len(ids), [
        ReviewQueueItem(
            f"import_collision:{row.id}",
            "import_collision",
            "held as a possible duplicate",
            [row],
        )
        for row in await _by_id(session, household_id, ids[:limit])
    ]


async def _exception_rows(
    session: AsyncSession, household_id: int, ids: Sequence[int]
) -> list[ExceptionRow]:
    """Return the exceptions with *ids*, in id order."""
    statement = (
        select(
            ReconciliationException.id,
            Statement.id,
            Account.id,
            Account.display_name,
            Statement.period_start,
            Statement.period_end,
            ReconciliationException.term,
            ReconciliationException.expected_minor,
            ReconciliationException.actual_minor,
            ReconciliationException.status,
            ReconciliationException.resolution_note,
        )
        .join(Statement, Statement.id == ReconciliationException.statement_id)
        .join(Account, Account.id == Statement.account_id)
        .where(
            ReconciliationException.household_id == household_id,
            ReconciliationException.id.in_(ids),
        )
        .order_by(ReconciliationException.id)
    )
    return [ExceptionRow(*row) for row in await session.execute(statement)]


async def review_queue(
    session: AsyncSession,
    household_id: int,
    kind: ReviewKind | None,
    limit: int,
) -> ReviewQueue:
    """Compute the open items, at most *limit* of each kind, writing nothing.

    Args:
        session: The session.
        household_id: The household.
        kind: The only kind to list; the counts are of every kind regardless.
        limit: The most items of one kind.
    """
    found: dict[ReviewKind, tuple[int, list[ReviewQueueItem]]] = {
        "unclassified": await _unclassified(session, household_id, limit)
    }
    transfers = (await transfer_review_items(session, household_id)).items
    paired: tuple[ReviewKind, ...] = ("ambiguous_transfer", "unmatched_card_payment")
    for wanted in paired:
        of_kind = [item for item in transfers if item.kind == wanted]
        found[wanted] = (
            len(of_kind),
            [
                ReviewQueueItem(
                    item.key,
                    wanted,
                    item.reason,
                    await _by_id(session, household_id, item.transaction_ids),
                )
                for item in of_kind[:limit]
            ],
        )
    found["import_collision"] = await _collisions(session, household_id, limit)
    open_ids = [row.id for row in await open_exceptions(session, household_id)]
    found["reconciliation_exception"] = (
        len(open_ids),
        [
            ReviewQueueItem(
                f"reconciliation_exception:{row.id}",
                "reconciliation_exception",
                f"the rows disagree with the statement's {row.term}",
                [],
                exception=row,
            )
            for row in await _exception_rows(session, household_id, open_ids[:limit])
        ],
    )
    return ReviewQueue(
        {name: count for name, (count, _) in found.items()},
        [
            item
            for name, (_, items) in found.items()
            if kind is None or name == kind
            for item in items
        ],
    )


async def statements(session: AsyncSession, household_id: int) -> list[StatementRow]:
    """Return every statement, by account and period, writing nothing."""
    states = await statement_states(session, household_id)
    names = {row.id: row.name for row in await accounts(session, household_id)}
    repository = HouseholdRepository(session, household_id)
    ids = [row.id for row in await repository.list(ReconciliationException)]
    exceptions: dict[int, list[ExceptionRow]] = {}
    for row in await _exception_rows(session, household_id, ids):
        exceptions.setdefault(row.statement_id, []).append(row)
    return [
        StatementRow(
            state.statement_id,
            state.account_id,
            names[state.account_id],
            state.period_start,
            state.period_end,
            state.state,
            state.opening_balance,
            state.closing_balance,
            exceptions.get(state.statement_id, []),
        )
        for state in states
    ]


def _month(day: date) -> int:
    """The month of *day*, counted so that the next one is one more."""
    return day.year * 12 + day.month - 1


async def statement_coverage(
    session: AsyncSession, household_id: int
) -> list[AccountCoverage]:
    """Return each account's months, in account id order.

    They run from the month its first statement ends in to that of its last one,
    or of the day it closed if that is later. An account with no statement has
    none.
    """
    repository = HouseholdRepository(session, household_id)
    ends: dict[int, set[int]] = {}
    for statement in await repository.list(Statement):
        ends.setdefault(statement.account_id, set()).add(_month(statement.period_end))
    found: list[AccountCoverage] = []
    for account in await repository.list(Account):
        covered = ends.get(account.id, set())
        months: list[CoverageMonth] = []
        if covered:
            last = max(covered)
            if account.closed_on is not None:
                last = max(last, _month(account.closed_on))
            months = [
                CoverageMonth(
                    f"{month // 12:04d}-{month % 12 + 1:02d}", month in covered
                )
                for month in range(min(covered), last + 1)
            ]
        found.append(AccountCoverage(account.id, account.display_name, months))
    return found


async def tags(
    session: AsyncSession, household_id: int, tag_id: int | None = None
) -> list[TagRow]:
    """Return the household's tags by name, or only the one with *tag_id*."""
    # A union, so a transaction with the tag twice over is one pair.
    tagged = union(
        select(TransactionTag.tag_id, TransactionTag.transaction_id).where(
            TransactionTag.household_id == household_id
        ),
        select(AllocationTag.tag_id, TransactionAllocation.transaction_id)
        .join(
            TransactionAllocation,
            TransactionAllocation.id == AllocationTag.allocation_id,
        )
        .where(AllocationTag.household_id == household_id),
    ).subquery()
    statement = (
        select(Tag.id, Tag.name, Tag.slug, func.count(tagged.c.transaction_id))
        .outerjoin(tagged, tagged.c.tag_id == Tag.id)
        .where(Tag.household_id == household_id)
        .group_by(Tag.id)
        .order_by(func.lower(Tag.name), Tag.id)
    )
    if tag_id is not None:
        statement = statement.where(Tag.id == tag_id)
    return [TagRow(*row) for row in (await session.execute(statement)).tuples()]
