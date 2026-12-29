"""The ledger rows behind a figure, and the files they were imported from."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import batched

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.definitions import EXCLUDED_STATUSES
from spendlens_api.analytics.filters import (
    LINE_AMOUNT,
    LINE_CATEGORY_ID,
    LINE_PERSON_ID,
    MetricFilter,
    apply,
    date_column,
    with_lines,
)
from spendlens_api.db.models import (
    Account,
    ImportJob,
    Merchant,
    RawTransaction,
    SourceFile,
    Transaction,
    TransactionAllocation,
)

__all__ = ["LedgerRow", "Source", "ledger_rows", "rows_by_id", "sources"]

# Keeps one statement's parameters under the driver's limit.
_BATCH = 10_000


@dataclass(frozen=True)
class LedgerRow:
    """A transaction or one line of it, its amount signed as the ledger holds it.

    ``id`` is the transaction's and ``on`` its date on the date basis it was
    read with. The amount, category and person are the line's, or of the whole
    transaction, whose person is the account's owner.
    """

    id: int
    account_id: int
    posting_date: date | None
    txn_date: date | None
    on: date
    amount_minor: int
    transaction_type: str
    merchant_id: int | None
    merchant_name: str | None
    category_id: int | None
    description: str
    person_id: int


@dataclass(frozen=True)
class Source:
    """Where one file printed a transaction."""

    file_name: str
    import_job_id: int
    row_ref: str


def _statement(
    filter: MetricFilter, *, lines: bool
) -> Select[
    int,
    int,
    date | None,
    date | None,
    date,
    int,
    str,
    int | None,
    str,
    int | None,
    str,
    int,
]:
    on = date_column(filter.date_basis)
    statement = (
        select(
            Transaction.id,
            Transaction.account_id,
            Transaction.posting_date,
            Transaction.txn_date,
            on,
            LINE_AMOUNT if lines else Transaction.amount_minor,
            Transaction.transaction_type,
            Transaction.merchant_id,
            Merchant.canonical_name,
            LINE_CATEGORY_ID if lines else Transaction.category_id,
            Transaction.description,
            LINE_PERSON_ID if lines else Account.owner_person_id,
        )
        .join(Account, Account.id == Transaction.account_id)
        .outerjoin(Merchant, Merchant.id == Transaction.merchant_id)
        .where(Transaction.status.not_in(EXCLUDED_STATUSES))
        .order_by(on, Transaction.id)
    )
    if lines:
        statement = with_lines(statement, filter.household_id).order_by(
            TransactionAllocation.id
        )
    return apply(statement, filter, lines=lines)


async def ledger_rows(session: AsyncSession, filter: MetricFilter) -> list[LedgerRow]:
    """Return the countable lines *filter* selects, oldest first.

    A split transaction has one row for each of its parts that matches.
    """
    statement = _statement(filter, lines=True)
    return [LedgerRow(*row) for row in await session.execute(statement)]


async def rows_by_id(
    session: AsyncSession, household_id: int, ids: Collection[int]
) -> list[LedgerRow]:
    """Return the household's countable transactions among *ids*, whole.

    They are oldest first, and a split one is a single row.
    """
    statement = _statement(MetricFilter(household_id=household_id), lines=False)
    found: list[LedgerRow] = []
    for chunk in batched(sorted(ids), _BATCH):
        narrowed = statement.where(Transaction.id.in_(chunk))
        found += [LedgerRow(*row) for row in await session.execute(narrowed)]
    return sorted(found, key=lambda row: (row.on, row.id))


async def sources(
    session: AsyncSession, household_id: int, ids: Collection[int]
) -> dict[int, Sequence[Source]]:
    """Return the sources of each of *ids* that has any, in import order."""
    found: dict[int, list[Source]] = {}
    for chunk in batched(sorted(ids), _BATCH):
        statement = (
            select(
                RawTransaction.transaction_id,
                SourceFile.original_filename,
                RawTransaction.import_job_id,
                RawTransaction.row_ref,
            )
            .join(ImportJob, ImportJob.id == RawTransaction.import_job_id)
            .join(SourceFile, SourceFile.id == ImportJob.source_file_id)
            .where(
                RawTransaction.household_id == household_id,
                RawTransaction.transaction_id.in_(chunk),
            )
            .order_by(RawTransaction.id)
        )
        for row_id, name, job_id, row_ref in await session.execute(statement):
            assert row_id is not None
            found.setdefault(row_id, []).append(Source(name, job_id, row_ref))
    return dict(found)
