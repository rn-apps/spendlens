"""Spend, income and the other metrics, with their breakdowns.

Amounts are integers in minor units, summed by the database over spend lines:
one per part of a split transaction and one per transaction without parts. A
category or a person is a line's; counts are of transactions. Rows in review are
in no result.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Literal

from sqlalchemy import (
    ColumnElement,
    Date,
    Select,
    String,
    and_,
    cast,
    func,
    literal_column,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from spendlens_api.analytics.definitions import (
    EXCLUDED_STATUSES,
    INCOME_TYPES,
    NON_SPEND_TYPES,
    OUTFLOW_TYPES,
    REFUND_TYPES,
)
from spendlens_api.analytics.filters import (
    LINE_AMOUNT,
    LINE_CATEGORY_ID,
    LINE_PERSON_ID,
    MetricFilter,
    apply,
    date_column,
    with_lines,
)
from spendlens_api.db.models import Account, Category, Merchant, Person, Transaction

__all__ = [
    "Dimension",
    "Key",
    "Measure",
    "MonthTotal",
    "Row",
    "Summary",
    "TrendDimension",
    "TrendRow",
    "breakdown",
    "daily_net_spend",
    "financing_cost",
    "gross_spend",
    "income",
    "monthly_totals",
    "net_spend",
    "non_spend_activity",
    "refunds",
    "summary",
    "trend",
]

TrendDimension = Literal["category", "top_category", "person", "account", "merchant"]
Dimension = TrendDimension | Literal["month"]
Measure = Literal["gross", "net"]
# The first day of the month for `month`, else a row id; `None` for rows that
# have no category or merchant.
Key = int | date | None

_MEASURE_TYPES: dict[Measure, tuple[str, ...]] = {
    "gross": OUTFLOW_TYPES,
    "net": OUTFLOW_TYPES + REFUND_TYPES,
}


@dataclass(frozen=True)
class Summary:
    """Every metric of one filter.

    ``review_count`` is the rows left out as suspected duplicates.
    ``other_count`` and ``other_outflow_minor`` describe the rows of type
    ``other``, which no metric reads.
    """

    gross_spend_minor: int
    refunds_minor: int
    net_spend_minor: int
    non_spend_activity_minor: int
    income_minor: int
    financing_cost_minor: int
    review_count: int
    other_count: int
    other_outflow_minor: int


@dataclass(frozen=True)
class Row:
    """One key of a breakdown."""

    key: Key
    label: str
    amount_minor: int


@dataclass(frozen=True)
class TrendRow:
    """One key of a trend in one month."""

    month: date
    key: Key
    label: str
    amount_minor: int


@dataclass(frozen=True)
class MonthTotal:
    """The net spend and income of the month that starts on ``month``."""

    month: date
    net_spend_minor: int
    income_minor: int


async def summary(session: AsyncSession, filter: MetricFilter) -> Summary:
    """Return all the metrics of *filter*, from one query."""
    kind = Transaction.transaction_type
    amount = LINE_AMOUNT
    counted = Transaction.status.not_in(EXCLUDED_STATUSES)

    def total(*conditions: ColumnElement[bool]) -> ColumnElement[int]:
        return func.coalesce(func.sum(amount).filter(counted, *conditions), 0)

    statement = select(
        total(kind.in_(OUTFLOW_TYPES)),
        total(kind.in_(REFUND_TYPES)),
        total(kind.in_(NON_SPEND_TYPES), amount < 0),
        total(kind.in_(INCOME_TYPES)),
        total(
            (kind == "interest")
            | and_(kind == "fee", Account.account_type == "credit_card")
        ),
        func.count(Transaction.id.distinct()).filter(~counted),
        func.count(Transaction.id.distinct()).filter(counted, kind == "other"),
        total(kind == "other", amount < 0),
    ).join_from(Transaction, Account, Account.id == Transaction.account_id)
    statement = with_lines(statement, filter.household_id)
    row = (await session.execute(apply(statement, filter, lines=True))).one()
    outflow, refunded, moved, earned, financing, review, other, other_out = (
        int(value) for value in row
    )
    return Summary(
        gross_spend_minor=-outflow,
        refunds_minor=refunded,
        net_spend_minor=-outflow - refunded,
        non_spend_activity_minor=-moved,
        income_minor=earned,
        financing_cost_minor=-financing,
        review_count=review,
        other_count=other,
        other_outflow_minor=-other_out,
    )


async def gross_spend(session: AsyncSession, filter: MetricFilter) -> int:
    """Return the purchases, fees, interest and cash advances."""
    return (await summary(session, filter)).gross_spend_minor


async def refunds(session: AsyncSession, filter: MetricFilter) -> int:
    """Return the refunds."""
    return (await summary(session, filter)).refunds_minor


async def net_spend(session: AsyncSession, filter: MetricFilter) -> int:
    """Return gross spend less refunds; negative if refunds are larger."""
    return (await summary(session, filter)).net_spend_minor


async def non_spend_activity(session: AsyncSession, filter: MetricFilter) -> int:
    """Return the card payments and transfers, counting each pair once."""
    return (await summary(session, filter)).non_spend_activity_minor


async def income(session: AsyncSession, filter: MetricFilter) -> int:
    """Return the income."""
    return (await summary(session, filter)).income_minor


async def financing_cost(session: AsyncSession, filter: MetricFilter) -> int:
    """Return all interest, and the fees charged to credit cards."""
    return (await summary(session, filter)).financing_cost_minor


def _keyed(
    filter: MetricFilter, dimension: Dimension
) -> tuple[Select[*tuple[Any, ...]], ColumnElement[Any], ColumnElement[str]]:
    """Return a statement of lines joined as *dimension* needs, its key and label."""
    statement: Select[*tuple[Any, ...]] = with_lines(
        select().select_from(Transaction), filter.household_id
    )
    uncategorized = literal_column("'Uncategorized'", String)
    match dimension:
        case "month":
            key = cast(
                func.date_trunc(
                    literal_column("'month'"), date_column(filter.date_basis)
                ),
                Date,
            )
            return statement, key, func.to_char(key, literal_column("'YYYY-MM'"))
        case "category":
            statement = statement.outerjoin(Category, Category.id == LINE_CATEGORY_ID)
            return (
                statement,
                LINE_CATEGORY_ID,
                func.coalesce(Category.name, uncategorized),
            )
        case "top_category":
            parent = aliased(Category)
            statement = statement.outerjoin(
                Category, Category.id == LINE_CATEGORY_ID
            ).outerjoin(parent, parent.id == Category.parent_id)
            return (
                statement,
                func.coalesce(Category.parent_id, Category.id),
                func.coalesce(parent.name, Category.name, uncategorized),
            )
        case "merchant":
            statement = statement.outerjoin(
                Merchant, Merchant.id == Transaction.merchant_id
            )
            return (
                statement,
                Transaction.merchant_id.expression,
                func.coalesce(
                    Merchant.canonical_name,
                    literal_column("'Unknown merchant'", String),
                ),
            )
        case "account":
            statement = statement.join(Account, Account.id == Transaction.account_id)
            return statement, Account.id.expression, Account.display_name.expression
        case "person":
            statement = statement.join(
                Account, Account.id == Transaction.account_id
            ).join(Person, Person.id == LINE_PERSON_ID)
            return statement, Person.id.expression, Person.display_name.expression


def _measured(
    statement: Select[*tuple[Any, ...]], filter: MetricFilter, measure: Measure
) -> Select[*tuple[Any, ...]]:
    return apply(statement, filter, lines=True).where(
        Transaction.status.not_in(EXCLUDED_STATUSES),
        Transaction.transaction_type.in_(_MEASURE_TYPES[measure]),
    )


async def breakdown(
    session: AsyncSession,
    filter: MetricFilter,
    dimension: Dimension,
    measure: Measure,
    *,
    limit: int | None = None,
) -> list[Row]:
    """Return gross or net spend by *dimension*, largest first, then by label.

    A key with no row of the measure's types is absent. A net amount is negative
    where refunds are larger than spend.
    """
    statement, key, label = _keyed(filter, dimension)
    amount = -func.sum(LINE_AMOUNT)
    statement = (
        _measured(statement, filter, measure)
        .add_columns(key, label, amount)
        .group_by(key, label)
        .order_by(amount.desc(), label, key)
        .limit(limit)
    )
    return [
        Row(row_key, row_label, int(total))
        for row_key, row_label, total in await session.execute(statement)
    ]


def _months(first: date, last: date) -> list[date]:
    start = first.year * 12 + first.month - 1
    end = last.year * 12 + last.month - 1
    return [date(index // 12, index % 12 + 1, 1) for index in range(start, end + 1)]


async def trend(
    session: AsyncSession,
    filter: MetricFilter,
    dimension: TrendDimension,
    measure: Measure,
) -> list[TrendRow]:
    """Return gross or net spend by month and *dimension*.

    Every key with a row in the range has one entry for every month of it, zero
    included, ordered by month, then label. An open end of the range is the
    first or last month that has a row.
    """
    statement, key, label = _keyed(filter, dimension)
    month = _keyed(filter, "month")[1]
    statement = (
        _measured(statement, filter, measure)
        .add_columns(month, key, label, -func.sum(LINE_AMOUNT))
        .group_by(month, key, label)
        .order_by(label, key)
    )
    amounts: dict[tuple[date, Key], int] = {}
    keys: dict[Key, str] = {}
    for row_month, row_key, row_label, total in await session.execute(statement):
        amounts[row_month, row_key] = int(total)
        keys[row_key] = row_label
    if not amounts:
        return []
    seen = [row_month for row_month, _ in amounts]
    return [
        TrendRow(each, row_key, row_label, amounts.get((each, row_key), 0))
        for each in _months(filter.date_from or min(seen), filter.date_to or max(seen))
        for row_key, row_label in keys.items()
    ]


async def daily_net_spend(
    session: AsyncSession, filter: MetricFilter
) -> dict[date, int]:
    """Return the net spend of each day that has a row counted in it, oldest first."""
    day = date_column(filter.date_basis)
    statement: Select[*tuple[Any, ...]] = with_lines(
        select().select_from(Transaction), filter.household_id
    )
    statement = (
        _measured(statement, filter, "net")
        .add_columns(day, -func.sum(LINE_AMOUNT))
        .group_by(day)
        .order_by(day)
    )
    return {row_day: int(total) for row_day, total in await session.execute(statement)}


async def monthly_totals(
    session: AsyncSession, filter: MetricFilter, *, as_of: date
) -> list[MonthTotal]:
    """Return net spend and income of 12 whole calendar months, oldest first.

    The last is the month of the filter's ``date_to``, or of *as_of* without
    one. The filter's dates limit nothing else, and a month without rows is
    zero.
    """
    end = filter.date_to or as_of
    last = end.replace(day=monthrange(end.year, end.month)[1])
    year, month_index = divmod(end.year * 12 + end.month - 12, 12)
    first = date(year, month_index + 1, 1)
    whole = replace(filter, date_from=first, date_to=last)

    statement, month, _ = _keyed(whole, "month")
    amount = LINE_AMOUNT
    kind = Transaction.transaction_type
    statement = (
        apply(statement, whole, lines=True)
        .where(Transaction.status.not_in(EXCLUDED_STATUSES))
        .add_columns(
            month,
            func.coalesce(-func.sum(amount).filter(kind.in_(_MEASURE_TYPES["net"])), 0),
            func.coalesce(func.sum(amount).filter(kind.in_(INCOME_TYPES)), 0),
        )
        .group_by(month)
    )
    totals = {
        row_month: (int(spent), int(earned))
        for row_month, spent, earned in await session.execute(statement)
    }
    return [
        MonthTotal(each, *totals.get(each, (0, 0))) for each in _months(first, last)
    ]
