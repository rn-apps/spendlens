"""Subscriptions and other charges that recur, and their price step-ups."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.definitions import EXCLUDED_STATUSES
from spendlens_api.analytics.filters import MetricFilter, apply
from spendlens_api.db.models import Merchant, Transaction

__all__ = [
    "Cadence",
    "ChargeRow",
    "RecurringSeries",
    "StepUp",
    "detect_series",
    "recurring_series",
]

Cadence = Literal["monthly", "annual"]

# Amounts within this share of each other are one price level.
AMOUNT_TOLERANCE_PERCENT = 10
MONTHLY_MIN_CHARGES = 3
MONTHLY_GAP_DAYS = range(25, 36)
ANNUAL_MIN_CHARGES = 2
ANNUAL_GAP_DAYS = range(350, 381)
STEP_UP_MIN_CHARGES_BEFORE = 2
INTERVAL_DAYS: dict[Cadence, int] = {"monthly": 30, "annual": 365}
CHARGES_PER_YEAR: dict[Cadence, int] = {"monthly": 12, "annual": 1}


@dataclass(frozen=True)
class ChargeRow:
    """A purchase, with its amount signed as the ledger holds it."""

    id: int
    merchant_id: int
    merchant_name: str
    charged_on: date
    amount_minor: int


@dataclass(frozen=True)
class StepUp:
    """A price rise that held until the latest charge."""

    old_amount_minor: int
    new_amount_minor: int
    first_charge_id_at_new_amount: int


@dataclass(frozen=True)
class RecurringSeries:
    """One merchant's recurring charge. Amounts are positive.

    ``typical_amount_minor`` is the median charge, or the median at the new
    price after a step-up. ``active`` is false once more than one and a half
    intervals have passed since ``last_billed``.
    """

    merchant_id: int
    merchant_name: str
    cadence: Cadence
    charge_ids: tuple[int, ...]
    last_billed: date
    typical_amount_minor: int
    annual_cost_minor: int
    active: bool
    step_up: StepUp | None


def _median(amounts: Sequence[int]) -> int:
    ordered = sorted(amounts)
    middle = len(ordered) // 2
    return (ordered[middle] + ordered[-middle - 1]) // 2


def _differs(amount: int, reference: int) -> bool:
    return abs(amount - reference) * 100 > reference * AMOUNT_TOLERANCE_PERCENT


def _latest(charges: Sequence[ChargeRow], gap_days: range) -> Sequence[ChargeRow]:
    """Return the last charges that follow each other by *gap_days*."""
    start = len(charges) - 1
    while (
        start > 0
        and (charges[start].charged_on - charges[start - 1].charged_on).days in gap_days
    ):
        start -= 1
    return charges[start:]


def _runs(charges: Sequence[ChargeRow]) -> list[list[ChargeRow]]:
    """Split *charges* wherever the price leaves the current run's first one."""
    runs = [[charges[0]]]
    for charge in charges[1:]:
        if _differs(-charge.amount_minor, -runs[-1][0].amount_minor):
            runs.append([charge])
        else:
            runs[-1].append(charge)
    return runs


def _step_up(runs: Sequence[Sequence[ChargeRow]]) -> StepUp | None:
    # Every earlier price must have held, so that amounts which merely vary,
    # such as everyday purchases, do not pass as a price rise.
    if len(runs) < 2 or any(len(run) < STEP_UP_MIN_CHARGES_BEFORE for run in runs[:-1]):
        return None
    old, new = (_median([-c.amount_minor for c in run]) for run in runs[-2:])
    if new <= old or not _differs(new, old):
        return None
    return StepUp(old, new, runs[-1][0].id)


def _level(
    charges: Sequence[ChargeRow], min_charges: int
) -> tuple[Sequence[ChargeRow], int, StepUp | None] | None:
    """Return the last charges with a settled price, that price and its rise.

    Prices from before one that did not hold are left behind.
    """
    runs = _runs(charges)
    for start in range(len(runs)):
        held = [charge for run in runs[start:] for charge in run]
        if len(held) < min_charges:
            break
        step_up = _step_up(runs[start:])
        # After a price that did not hold, the old one must be settled itself.
        if step_up is not None and (start == 0 or len(runs[start]) >= min_charges):
            return held, step_up.new_amount_minor, step_up
        amounts = [-charge.amount_minor for charge in held]
        typical = _median(amounts)
        if not any(_differs(amount, typical) for amount in amounts):
            return held, typical, None
    return None


def _series(charges: Sequence[ChargeRow], as_of: date) -> RecurringSeries | None:
    rules: tuple[tuple[Cadence, range, int], ...] = (
        ("monthly", MONTHLY_GAP_DAYS, MONTHLY_MIN_CHARGES),
        ("annual", ANNUAL_GAP_DAYS, ANNUAL_MIN_CHARGES),
    )
    for cadence, gap_days, min_charges in rules:
        level = _level(_latest(charges, gap_days), min_charges)
        if level is None:
            continue
        held, typical, step_up = level
        last = held[-1]
        return RecurringSeries(
            merchant_id=last.merchant_id,
            merchant_name=last.merchant_name,
            cadence=cadence,
            charge_ids=tuple(charge.id for charge in held),
            last_billed=last.charged_on,
            typical_amount_minor=typical,
            annual_cost_minor=typical * CHARGES_PER_YEAR[cadence],
            active=(as_of - last.charged_on).days * 2 <= INTERVAL_DAYS[cadence] * 3,
            step_up=step_up,
        )
    return None


def detect_series(rows: Iterable[ChargeRow], *, as_of: date) -> list[RecurringSeries]:
    """Return the merchants whose charges recur, costliest per year first.

    A merchant's charges are judged together, from the latest back to the first
    break in rhythm or price: a skipped month long ago does not hide a series,
    but another purchase beside the latest charges does. *as_of* decides which series are still active.
    """
    by_merchant: dict[int, list[ChargeRow]] = {}
    for row in sorted(rows, key=lambda row: (row.charged_on, row.id)):
        by_merchant.setdefault(row.merchant_id, []).append(row)
    found = [
        series
        for charges in by_merchant.values()
        if (series := _series(charges, as_of)) is not None
    ]
    return sorted(
        found,
        key=lambda s: (-s.annual_cost_minor, s.merchant_name, s.merchant_id),
    )


async def recurring_series(
    session: AsyncSession, filter: MetricFilter, *, as_of: date
) -> list[RecurringSeries]:
    """Return the recurring series among the purchases *filter* selects."""
    statement = (
        select(
            Transaction.id,
            Merchant.id,
            Merchant.canonical_name,
            Transaction.ledger_date,
            Transaction.amount_minor,
        )
        .join(Merchant, Merchant.id == Transaction.merchant_id)
        .where(
            Transaction.transaction_type == "purchase",
            Transaction.status.not_in(EXCLUDED_STATUSES),
        )
    )
    rows = await session.execute(apply(statement, filter))
    return detect_series((ChargeRow(*row) for row in rows), as_of=as_of)
