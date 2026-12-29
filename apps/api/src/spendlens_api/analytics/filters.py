"""The filter every metric, detector and listing takes, and its SQL form."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import ColumnElement, Select, false, func, or_, select

from spendlens_api.db.models import (
    Account,
    Category,
    Merchant,
    Transaction,
    TransactionTag,
)

__all__ = ["DateBasis", "MetricFilter", "apply", "date_column"]

DateBasis = Literal["posting", "transaction"]


@dataclass(frozen=True)
class MetricFilter:
    """Which of a household's transactions to read.

    Dates are inclusive. An empty set does not filter. A person matches the
    owner of the account. A top-level category or a parent merchant includes its
    children. ``uncategorized`` selects the rows with no category, in addition
    to any ``category_ids``. A row matches ``tag_ids`` if it has any of them,
    and counts once however many it has.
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


def apply[*Ts](statement: Select[*Ts], filter: MetricFilter) -> Select[*Ts]:
    """Restrict *statement*, which selects from ``Transaction``, to *filter*.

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
    if filter.person_ids:
        owned = select(Account.id).where(
            Account.household_id == household_id,
            Account.owner_person_id.in_(filter.person_ids),
        )
        conditions.append(Transaction.account_id.in_(owned))
    if filter.category_ids or filter.uncategorized:
        within = false()
        if filter.category_ids:
            categories = select(Category.id).where(
                Category.household_id == household_id,
                or_(
                    Category.id.in_(filter.category_ids),
                    Category.parent_id.in_(filter.category_ids),
                ),
            )
            within = Transaction.category_id.in_(categories)
        if filter.uncategorized:
            within = or_(within, Transaction.category_id.is_(None))
        conditions.append(within)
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
    if filter.tag_ids:
        tagged = select(TransactionTag.transaction_id).where(
            TransactionTag.household_id == household_id,
            TransactionTag.tag_id.in_(filter.tag_ids),
        )
        conditions.append(Transaction.id.in_(tagged))
    return statement.where(*conditions)
