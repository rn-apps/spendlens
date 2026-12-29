"""The filter every metric, detector and listing takes, and its SQL form."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Select,
    and_,
    cast,
    false,
    func,
    or_,
    select,
)

from spendlens_api.db.models import (
    Account,
    AllocationTag,
    Category,
    Merchant,
    Transaction,
    TransactionAllocation,
    TransactionTag,
)

__all__ = [
    "LINE_AMOUNT",
    "LINE_CATEGORY_ID",
    "LINE_CATEGORY_SOURCE",
    "LINE_PERSON_ID",
    "DateBasis",
    "MetricFilter",
    "apply",
    "date_column",
    "matching_amount",
    "with_lines",
]

DateBasis = Literal["posting", "transaction"]

# The values of a spend line, in a statement that `with_lines` has joined. A
# line is one part of a split transaction, or a transaction without parts.
LINE_AMOUNT: ColumnElement[int] = func.coalesce(
    TransactionAllocation.amount_minor, Transaction.amount_minor
)
LINE_CATEGORY_ID: ColumnElement[int | None] = func.coalesce(
    TransactionAllocation.category_id, Transaction.category_id
)
LINE_CATEGORY_SOURCE: ColumnElement[str | None] = func.coalesce(
    TransactionAllocation.category_source, Transaction.category_source
)
# The statement must join the transaction's account too.
LINE_PERSON_ID: ColumnElement[int] = func.coalesce(
    TransactionAllocation.person_id, Account.owner_person_id
)


@dataclass(frozen=True)
class MetricFilter:
    """Which of a household's transactions to read.

    Dates are inclusive. An empty set does not filter. A person, a category,
    ``uncategorized`` and ``tag_ids`` match spend lines: a line's person is its
    part's, or else the owner of the account, its category its part's, or else
    the transaction's, and its tags the transaction's and its part's. A
    top-level category or a parent merchant includes its children.
    ``uncategorized`` selects the lines with no category, in addition to any
    ``category_ids``. A line matches ``tag_ids`` if it has any of them, and
    counts once however many it has.
    """

    household_id: int
    date_from: date | None = None
    date_to: date | None = None
    date_basis: DateBasis = "posting"
    person_ids: frozenset[int] = frozenset()
    account_ids: frozenset[int] = frozenset()
    category_ids: frozenset[int] = frozenset()
    merchant_ids: frozenset[int] = frozenset()
    transaction_types: frozenset[str] = frozenset()
    uncategorized: bool = False
    tag_ids: frozenset[int] = frozenset()


def date_column(basis: DateBasis) -> ColumnElement[date]:
    """Return the date of a transaction on *basis*.

    Either basis falls back to the other date for a row whose source prints
    only one.
    """
    if basis == "posting":
        return Transaction.ledger_date.expression
    return func.coalesce(Transaction.txn_date, Transaction.posting_date)


def with_lines[*Ts](statement: Select[*Ts], household_id: int) -> Select[*Ts]:
    """Join *statement*, which selects from ``Transaction``, to its spend lines.

    It then has one row per part of a split transaction and one per transaction
    without parts.
    """
    return statement.outerjoin_from(
        Transaction,
        TransactionAllocation,
        and_(
            TransactionAllocation.transaction_id == Transaction.id,
            TransactionAllocation.household_id == household_id,
        ),
    )


def _line_conditions(filter: MetricFilter) -> list[ColumnElement[bool]]:
    """The conditions of *filter* that one spend line must meet, all of them."""
    household_id = filter.household_id
    conditions: list[ColumnElement[bool]] = []
    if filter.person_ids:
        # Not correlated: the outer statement may join the same table.
        owned = (
            select(Account.id)
            .where(
                Account.household_id == household_id,
                Account.owner_person_id.in_(filter.person_ids),
            )
            .correlate(None)
        )
        # `LINE_PERSON_ID` without needing the account joined.
        conditions.append(
            or_(
                TransactionAllocation.person_id.in_(filter.person_ids),
                and_(
                    TransactionAllocation.person_id.is_(None),
                    Transaction.account_id.in_(owned),
                ),
            )
        )
    if filter.category_ids or filter.uncategorized:
        within = false()
        if filter.category_ids:
            categories = (
                select(Category.id)
                .where(
                    Category.household_id == household_id,
                    or_(
                        Category.id.in_(filter.category_ids),
                        Category.parent_id.in_(filter.category_ids),
                    ),
                )
                .correlate(None)
            )
            within = LINE_CATEGORY_ID.in_(categories)
        if filter.uncategorized:
            within = or_(within, LINE_CATEGORY_ID.is_(None))
        conditions.append(within)
    if filter.tag_ids:
        on_whole = (
            select(TransactionTag.transaction_id)
            .where(
                TransactionTag.household_id == household_id,
                TransactionTag.tag_id.in_(filter.tag_ids),
            )
            .correlate(None)
        )
        on_part = (
            select(AllocationTag.allocation_id)
            .where(
                AllocationTag.household_id == household_id,
                AllocationTag.tag_id.in_(filter.tag_ids),
            )
            .correlate(None)
        )
        conditions.append(
            or_(Transaction.id.in_(on_whole), TransactionAllocation.id.in_(on_part))
        )
    return conditions


def matching_amount(filter: MetricFilter) -> ColumnElement[int]:
    """Return the sum of a transaction's lines that match *filter*.

    Only its category, ``uncategorized``, person and tags narrow the lines.
    Without them, or for a transaction without parts, it is the whole amount.
    The statement must select from ``Transaction``, restricted by `apply`.
    """
    on_line = _line_conditions(filter)
    if not on_line:
        return Transaction.amount_minor.expression
    matching = (
        select(func.sum(TransactionAllocation.amount_minor))
        .where(
            TransactionAllocation.transaction_id == Transaction.id,
            TransactionAllocation.household_id == filter.household_id,
            *on_line,
        )
        .correlate(Transaction)
        .scalar_subquery()
    )
    # A sum of integers is a `numeric`, which would not stay an `int`.
    return cast(func.coalesce(matching, Transaction.amount_minor), BigInteger)


def apply[*Ts](
    statement: Select[*Ts], filter: MetricFilter, *, lines: bool = False
) -> Select[*Ts]:
    """Restrict *statement*, which selects from ``Transaction``, to *filter*.

    With *lines*, *statement* has been joined by `with_lines` and keeps the
    lines that match. Without it, a transaction is kept when at least one of its
    lines matches, and no row is added.

    No status is excluded here: a metric does that itself.
    """
    household_id = filter.household_id
    on = date_column(filter.date_basis)
    conditions: list[ColumnElement[bool]] = [Transaction.household_id == household_id]
    if filter.date_from is not None:
        conditions.append(on >= filter.date_from)
    if filter.date_to is not None:
        conditions.append(on <= filter.date_to)
    if filter.account_ids:
        conditions.append(Transaction.account_id.in_(filter.account_ids))
    if filter.merchant_ids:
        merchants = select(Merchant.id).where(
            Merchant.household_id == household_id,
            or_(
                Merchant.id.in_(filter.merchant_ids),
                Merchant.parent_merchant_id.in_(filter.merchant_ids),
            ),
        )
        conditions.append(Transaction.merchant_id.in_(merchants))
    if filter.transaction_types:
        conditions.append(Transaction.transaction_type.in_(filter.transaction_types))
    if on_line := _line_conditions(filter):
        if lines:
            conditions += on_line
        else:
            matching = (
                with_lines(select(Transaction.id), household_id)
                .where(Transaction.household_id == household_id, *on_line)
                .correlate(None)
            )
            conditions.append(Transaction.id.in_(matching))
    return statement.where(*conditions)
