"""Spending spikes, and the refund, fee, interest and cash advance listings.

Amounts add up spend lines: the parts of a split transaction, or a transaction
without parts. Each listing names a transaction once.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.definitions import (
    EXCLUDED_STATUSES,
    OUTFLOW_TYPES,
    REFUND_TYPES,
)
from spendlens_api.analytics.filters import (
    LINE_AMOUNT,
    LINE_CATEGORY_ID,
    MetricFilter,
    apply,
    date_column,
    with_lines,
)
from spendlens_api.analytics.metrics import Key, breakdown, summary, trend
from spendlens_api.db.models import Account, Merchant, Transaction

__all__ = [
    "CashAdvance",
    "CashAdvances",
    "ChargeTotal",
    "FeesAndInterest",
    "RefundSummary",
    "Spike",
    "cash_advances",
    "detect_spikes",
    "fees_and_interest",
    "refund_summary",
    "spikes",
]

BASELINE_MONTHS = 6
MIN_BASELINE_MONTHS_IN_RANGE = 3
# A spike is more than this many times the baseline, as a fraction.
SPIKE_RATIO = (3, 2)
SPIKE_FLOOR_MINOR = 5000


@dataclass(frozen=True)
class Spike:
    """A month in which one category's net spend jumped.

    ``category_id`` is ``None`` for the rows with no category.
    """

    category_id: int | None
    month: date
    current_minor: int
    baseline_minor: int
    transaction_ids: tuple[int, ...]


@dataclass(frozen=True)
class RefundSummary:
    """One merchant's refunds; no merchant for the rows that have none."""

    merchant_id: int | None
    merchant_name: str | None
    total_minor: int
    count: int
    transaction_ids: tuple[int, ...]


@dataclass(frozen=True)
class ChargeTotal:
    """Fees or interest of one account or one month."""

    transaction_type: str
    key: Key
    label: str
    amount_minor: int
    transaction_ids: tuple[int, ...]


@dataclass(frozen=True)
class FeesAndInterest:
    """Fees and interest, in total, by account and by month."""

    fee_minor: int
    interest_minor: int
    by_account: tuple[ChargeTotal, ...]
    by_month: tuple[ChargeTotal, ...]
    transaction_ids: tuple[int, ...]


@dataclass(frozen=True)
class CashAdvance:
    """One cash advance, as a positive amount."""

    transaction_id: int
    advanced_on: date
    account_id: int
    account_name: str
    merchant_name: str | None
    amount_minor: int


@dataclass(frozen=True)
class CashAdvances:
    """Every cash advance, oldest first, and their total."""

    items: tuple[CashAdvance, ...]
    total_minor: int
    transaction_ids: tuple[int, ...]


def _month_index(day: date) -> int:
    return day.year * 12 + day.month - 1


def detect_spikes(
    monthly_net_by_category: Mapping[int | None, Mapping[date, int]],
) -> list[Spike]:
    """Return the spikes, by month, then largest first, with no transaction ids.

    Months are keyed by their first day. The data's range starts at the earliest
    month of any category. The baseline is the mean of the months of that range
    among the six before, counting a month a category lacks as zero.
    """
    months = [m for by_month in monthly_net_by_category.values() for m in by_month]
    if not months:
        return []
    first = _month_index(min(months))
    numerator, denominator = SPIKE_RATIO
    found: list[Spike] = []
    for category_id, by_month in monthly_net_by_category.items():
        amounts = {_month_index(month): amount for month, amount in by_month.items()}
        for month, current in by_month.items():
            index = _month_index(month)
            if index - first < MIN_BASELINE_MONTHS_IN_RANGE:
                continue
            # A month before the data starts is unknown, not a month of no spend.
            before = range(max(first, index - BASELINE_MONTHS), index)
            baseline = sum(amounts.get(each, 0) for each in before) // len(before)
            # Refunds can make a baseline negative; a spike is still spend.
            if (
                current > 0
                and current * denominator > baseline * numerator
                and current - baseline >= SPIKE_FLOOR_MINOR
            ):
                found.append(Spike(category_id, month, current, baseline, ()))
    return sorted(found, key=lambda s: (s.month, -s.current_minor, s.category_id or 0))


def _rows[*Ts](
    statement: Select[*Ts], filter: MetricFilter, *types: str
) -> Select[*Ts]:
    """Restrict *statement* to the filter's countable lines of *types*."""
    on = date_column(filter.date_basis)
    return (
        apply(with_lines(statement, filter.household_id), filter, lines=True)
        .where(
            Transaction.status.not_in(EXCLUDED_STATUSES),
            Transaction.transaction_type.in_(types),
        )
        .order_by(on, Transaction.id)
    )


async def spikes(session: AsyncSession, filter: MetricFilter) -> list[Spike]:
    """Return the spikes in the months of *filter*'s range.

    The baseline reads the months before ``date_from``, and a month is judged
    whole even if ``date_from`` falls inside it.
    """
    history = replace(filter, date_from=None)
    monthly: dict[int | None, dict[date, int]] = {}
    for row in await trend(session, history, "category", "net"):
        assert row.key is None or isinstance(row.key, int)
        monthly.setdefault(row.key, {})[row.month] = row.amount_minor
    found = [
        spike
        for spike in detect_spikes(monthly)
        if filter.date_from is None or spike.month >= filter.date_from.replace(day=1)
    ]
    if not found:
        return []
    on = date_column(filter.date_basis)
    statement = select(Transaction.id, LINE_CATEGORY_ID, on).distinct()
    ids: dict[tuple[int | None, date], list[int]] = {}
    for row_id, category_id, day in await session.execute(
        _rows(statement, history, *OUTFLOW_TYPES, *REFUND_TYPES)
    ):
        ids.setdefault((category_id, day.replace(day=1)), []).append(row_id)
    return [
        replace(spike, transaction_ids=tuple(ids[spike.category_id, spike.month]))
        for spike in found
    ]


async def refund_summary(
    session: AsyncSession, filter: MetricFilter
) -> list[RefundSummary]:
    """Return the refunds by merchant, largest total first."""
    statement = (
        select(
            Transaction.merchant_id,
            Merchant.canonical_name,
            func.sum(LINE_AMOUNT),
            func.count(Transaction.id.distinct()),
            func.array_agg(
                aggregate_order_by(Transaction.id.distinct(), Transaction.id)
            ),
        )
        .outerjoin(Merchant, Merchant.id == Transaction.merchant_id)
        .where(
            Transaction.status.not_in(EXCLUDED_STATUSES),
            Transaction.transaction_type.in_(REFUND_TYPES),
        )
        .group_by(Transaction.merchant_id, Merchant.canonical_name)
        .order_by(func.sum(LINE_AMOUNT).desc(), Merchant.canonical_name)
    )
    return [
        RefundSummary(merchant_id, name, int(total), count, tuple(ids))
        for merchant_id, name, total, count, ids in await session.execute(
            apply(with_lines(statement, filter.household_id), filter, lines=True)
        )
    ]


def _only(filter: MetricFilter, transaction_type: str) -> MetricFilter | None:
    """Narrow *filter* to one type, or ``None`` if it already excludes it."""
    if filter.transaction_types and transaction_type not in filter.transaction_types:
        return None
    return replace(filter, transaction_types=frozenset({transaction_type}))


async def fees_and_interest(
    session: AsyncSession, filter: MetricFilter
) -> FeesAndInterest:
    """Return the fees and interest *filter* selects."""
    totals = {"fee": 0, "interest": 0}
    by_account: list[ChargeTotal] = []
    by_month: list[ChargeTotal] = []
    every: list[int] = []
    on = date_column(filter.date_basis)
    for kind in totals:
        narrowed = _only(filter, kind)
        if narrowed is None:
            continue
        account_ids: dict[Key, list[int]] = {}
        month_ids: dict[date, list[int]] = {}
        statement = select(Transaction.id, Transaction.account_id, on).distinct()
        for row_id, account_id, day in await session.execute(
            _rows(statement, narrowed, kind)
        ):
            account_ids.setdefault(account_id, []).append(row_id)
            month_ids.setdefault(day.replace(day=1), []).append(row_id)
            every.append(row_id)
        totals[kind] = (await summary(session, narrowed)).gross_spend_minor
        by_account += [
            ChargeTotal(
                kind, row.key, row.label, row.amount_minor, tuple(account_ids[row.key])
            )
            for row in await breakdown(session, narrowed, "account", "gross")
        ]
        months = {
            row.key: row for row in await breakdown(session, narrowed, "month", "gross")
        }
        by_month += [
            ChargeTotal(
                kind,
                month,
                months[month].label,
                months[month].amount_minor,
                tuple(month_ids[month]),
            )
            for month in sorted(month_ids)
        ]
    return FeesAndInterest(
        fee_minor=totals["fee"],
        interest_minor=totals["interest"],
        by_account=tuple(by_account),
        by_month=tuple(by_month),
        transaction_ids=tuple(sorted(every)),
    )


async def cash_advances(session: AsyncSession, filter: MetricFilter) -> CashAdvances:
    """Return each cash advance *filter* selects, and their total."""
    narrowed = _only(filter, "cash_advance")
    if narrowed is None:
        return CashAdvances((), 0, ())
    statement = (
        select(
            Transaction.id,
            date_column(filter.date_basis),
            Account.id,
            Account.display_name,
            Merchant.canonical_name,
            -func.sum(LINE_AMOUNT),
        )
        .join(Account, Account.id == Transaction.account_id)
        .outerjoin(Merchant, Merchant.id == Transaction.merchant_id)
        .group_by(Transaction.id, Account.id, Merchant.id)
    )
    items = tuple(
        CashAdvance(*row)
        for row in await session.execute(_rows(statement, narrowed, "cash_advance"))
    )
    return CashAdvances(
        items=items,
        total_minor=(await summary(session, narrowed)).gross_spend_minor,
        transaction_ids=tuple(item.transaction_id for item in items),
    )
