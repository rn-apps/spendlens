"""Ways to reduce outflow, ranked, with each saving counted once.

The detectors are pure and state what a statement cannot tell; only
`detect_savings` and `set_status` write.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Literal

from rn_forge.commons.exceptions import AppException
from rn_forge.sqlalchemy import upsert
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.definitions import OUTFLOW_TYPES, REFUND_TYPES
from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.recurring import (
    CHARGES_PER_YEAR,
    RecurringSeries,
    recurring_series,
)
from spendlens_api.analytics.rows import LedgerRow, ledger_rows
from spendlens_api.db.models import Account, Category, SavingsOpportunity
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.audit import record_event

__all__ = [
    "ALLOWED_MOVES",
    "OPPORTUNITY_TYPES",
    "CategoryInfo",
    "InvalidTransition",
    "Opportunity",
    "OpportunityNotFound",
    "OpportunityType",
    "Status",
    "Uncertainty",
    "check_move",
    "counted_total",
    "creep",
    "detect_savings",
    "discretionary_overspend",
    "duplicated_services",
    "interest_and_fees",
    "price_increases",
    "rank",
    "ranked_opportunities",
    "set_status",
    "unused_subscriptions",
]

OpportunityType = Literal[
    "unused_subscription",
    "duplicated_service",
    "creep",
    "discretionary_overspend",
    "interest_and_fees",
    "price_increase",
]
# The order breaks ties between equal effects.
OPPORTUNITY_TYPES: tuple[OpportunityType, ...] = (
    "unused_subscription",
    "duplicated_service",
    "creep",
    "discretionary_overspend",
    "interest_and_fees",
    "price_increase",
)
Uncertainty = Literal["low", "medium", "high"]
Status = Literal["proposed", "accepted", "rejected", "completed"]

ALLOWED_MOVES: Mapping[str, tuple[Status, ...]] = {
    "proposed": ("accepted", "rejected"),
    "accepted": ("completed", "rejected"),
    "rejected": ("proposed",),
    "completed": (),
}

CREEP_WINDOWS = (3, 6, 12)
CREEP_PERCENT = 10
CREEP_FLOOR_MINOR = 5000
OVERSPEND_MONTHS = 3
# Top-level categories whose recurring charges are bills, not subscriptions.
_BILLS = frozenset({"housing", "utilities", "insurance", "fees"})
_ENTITY = "savings_opportunity"
_ACTOR = "savings-detect"


class InvalidTransition(AppException):
    """An opportunity cannot move from its status to the one asked for."""


class OpportunityNotFound(AppException):
    """The household has no savings opportunity with the id."""


@dataclass(frozen=True)
class Opportunity:
    """One way to save, with the transactions that justify it.

    ``counted`` says whether its effect enters the ranked total.
    """

    type: OpportunityType
    key: str
    title: str
    evidence_transaction_ids: tuple[int, ...]
    est_annual_effect_minor: int
    assumptions: str
    uncertainty: Uncertainty
    id: int = 0
    status: Status = "proposed"
    status_note: str | None = None
    counted: bool = True


@dataclass(frozen=True)
class CategoryInfo:
    """What the overspend detector needs of a category."""

    name: str
    discretionary: bool


def unused_subscriptions(
    series: Iterable[RecurringSeries], bill_slugs: Mapping[int, str]
) -> list[Opportunity]:
    """Propose dropping each active series that is not a bill.

    *bill_slugs* is the slug of the top-level category of each merchant's
    charges; a merchant without one is not taken for a bill.
    """
    return [
        Opportunity(
            type="unused_subscription",
            key=f"merchant:{each.merchant_id}",
            title=f"Subscription: {each.merchant_name}",
            evidence_transaction_ids=each.charge_ids,
            est_annual_effect_minor=each.annual_cost_minor,
            assumptions="Usage is unknown: statements cannot show whether this "
            "is used.",
            uncertainty="high",
        )
        for each in series
        if each.active and bill_slugs.get(each.merchant_id) not in _BILLS
    ]


def duplicated_services(
    series: Iterable[RecurringSeries], categories: Mapping[int, int | None]
) -> list[Opportunity]:
    """Propose keeping only the costliest active series of a category.

    *categories* is each merchant's category; a merchant without one is skipped.
    """
    groups: dict[int, list[RecurringSeries]] = {}
    for each in series:
        category = categories.get(each.merchant_id)
        if each.active and category is not None:
            groups.setdefault(category, []).append(each)
    return [
        Opportunity(
            type="duplicated_service",
            key=f"category:{category}",
            title="Similar services: "
            + ", ".join(sorted(each.merchant_name for each in group)),
            evidence_transaction_ids=tuple(
                sorted(i for each in group for i in each.charge_ids)
            ),
            est_annual_effect_minor=sum(each.annual_cost_minor for each in group)
            - max(each.annual_cost_minor for each in group),
            assumptions="The household may need all of these services.",
            uncertainty="high",
        )
        for category, group in sorted(groups.items())
        if len(group) > 1
    ]


def _month(day: date) -> int:
    return day.year * 12 + day.month - 1


def _last_full_month(as_of: date) -> int:
    ends_month = (as_of + timedelta(days=1)).month != as_of.month
    return _month(as_of) if ends_month else _month(as_of) - 1


def _spend_by_category(rows: Iterable[LedgerRow]) -> dict[int, list[LedgerRow]]:
    found: dict[int, list[LedgerRow]] = {}
    for row in rows:
        if (
            row.category_id is not None
            and row.transaction_type in OUTFLOW_TYPES + REFUND_TYPES
        ):
            found.setdefault(row.category_id, []).append(row)
    return found


def _within(rows: Iterable[LedgerRow], first: int, last: int) -> list[LedgerRow]:
    return [row for row in rows if first <= _month(row.on) <= last]


def _evidence(rows: Iterable[LedgerRow]) -> tuple[int, ...]:
    """Each transaction of *rows* once, in their order."""
    return tuple(dict.fromkeys(row.id for row in rows))


def _net(rows: Iterable[LedgerRow]) -> int:
    return -sum(row.amount_minor for row in rows)


def creep(
    rows: Sequence[LedgerRow], names: Mapping[int, str], *, as_of: date
) -> list[Opportunity]:
    """Flag categories whose net spend rose over the window before.

    Windows end with the last full month at *as_of*, and each needs twice its
    length of data. A category without spending in more than half the months of
    a window is no trend, nor over a shorter one: a yearly bill, or two trips.
    Only a category's longest flagged window is returned. *names* are the
    categories' names by id.
    """
    if not rows:
        return []
    start = min(_month(row.on) for row in rows)
    last = _last_full_month(as_of)
    found: list[Opportunity] = []
    for category, spent in sorted(_spend_by_category(rows).items()):
        for window in reversed(CREEP_WINDOWS):
            if last - start + 1 < 2 * window:
                continue
            recent_rows = _within(spent, last - window + 1, last)
            months = {_month(row.on) for row in recent_rows if row.amount_minor < 0}
            if 2 * len(months) <= window:
                break
            recent = _net(recent_rows)
            baseline = _net(_within(spent, last - 2 * window + 1, last - window))
            if (
                recent * 100 <= baseline * (100 + CREEP_PERCENT)
                or recent - baseline < CREEP_FLOOR_MINOR
            ):
                continue
            found.append(
                Opportunity(
                    type="creep",
                    key=f"category:{category}:{window}m",
                    title=f"Rising spend: {names[category]} over {window} months",
                    evidence_transaction_ids=_evidence(recent_rows),
                    est_annual_effect_minor=(recent - baseline) * 12 // window,
                    assumptions="Not adjusted for seasonality or one-off spend.",
                    uncertainty="medium",
                )
            )
            break
    return found


def discretionary_overspend(
    rows: Sequence[LedgerRow],
    categories: Mapping[int, CategoryInfo],
    targets: Mapping[int, int],
    *,
    as_of: date,
) -> list[Opportunity]:
    """Flag discretionary categories that average more than their target.

    *targets* is the monthly target by category id, in minor units. The mean is
    of the last three full months at *as_of*.
    """
    if not rows:
        return []
    last = _last_full_month(as_of)
    first = last - OVERSPEND_MONTHS + 1
    if min(_month(row.on) for row in rows) > first:
        return []
    found: list[Opportunity] = []
    for category, spent in sorted(_spend_by_category(rows).items()):
        info = categories.get(category)
        if info is None or not info.discretionary or category not in targets:
            continue
        recent = _within(spent, first, last)
        over = _net(recent) - targets[category] * OVERSPEND_MONTHS
        effect = over * 12 // OVERSPEND_MONTHS
        if effect <= 0:
            continue
        found.append(
            Opportunity(
                type="discretionary_overspend",
                key=f"category:{category}",
                title=f"Above target: {info.name}",
                evidence_transaction_ids=_evidence(recent),
                est_annual_effect_minor=effect,
                assumptions="The target is your own.",
                uncertainty="medium",
            )
        )
    return found


def interest_and_fees(
    rows: Iterable[LedgerRow], account_names: Mapping[int, str], *, days: int
) -> list[Opportunity]:
    """Propose avoiding each account's interest and fees, scaled to a year.

    *days* is the length of the range *rows* were read from.
    """
    charged: dict[int, list[LedgerRow]] = {}
    for row in rows:
        if row.transaction_type in ("interest", "fee"):
            charged.setdefault(row.account_id, []).append(row)
    return [
        Opportunity(
            type="interest_and_fees",
            key=f"account:{account}",
            title=f"Interest and fees: {account_names[account]}",
            evidence_transaction_ids=_evidence(found),
            est_annual_effect_minor=_net(found) * 365 // days,
            assumptions="Avoiding them depends on when payments are made.",
            uncertainty="high",
        )
        for account, found in sorted(charged.items())
        if _net(found) > 0
    ]


def price_increases(series: Iterable[RecurringSeries]) -> list[Opportunity]:
    """Propose undoing each active series' price step-up."""
    return [
        Opportunity(
            type="price_increase",
            key=f"merchant:{each.merchant_id}",
            title=f"Price rise: {each.merchant_name}",
            evidence_transaction_ids=each.charge_ids,
            est_annual_effect_minor=(
                each.step_up.new_amount_minor - each.step_up.old_amount_minor
            )
            * CHARGES_PER_YEAR[each.cadence],
            assumptions="A cheaper alternative or the old price needs to be confirmed.",
            uncertainty="medium",
        )
        for each in series
        if each.active and each.step_up is not None
    ]


def rank(opportunities: Iterable[Opportunity]) -> list[Opportunity]:
    """Order by effect, then type, then id, and mark what the total counts.

    One is not counted if it is rejected, or if a counted one above it already
    holds any of its transactions.
    """
    ordered = sorted(
        opportunities,
        key=lambda o: (
            -o.est_annual_effect_minor,
            OPPORTUNITY_TYPES.index(o.type),
            o.id,
        ),
    )
    taken: set[int] = set()
    ranked: list[Opportunity] = []
    for each in ordered:
        counted = each.status != "rejected" and taken.isdisjoint(
            each.evidence_transaction_ids
        )
        if counted:
            taken.update(each.evidence_transaction_ids)
        ranked.append(replace(each, counted=counted))
    return ranked


def counted_total(opportunities: Iterable[Opportunity]) -> int:
    """Return the sum of the counted effects."""
    return sum(o.est_annual_effect_minor for o in opportunities if o.counted)


def check_move(current: str, new: str) -> None:
    """Check that a status may follow another.

    Raises:
        InvalidTransition: it may not.
    """
    if new not in ALLOWED_MOVES.get(current, ()):
        raise InvalidTransition("an opportunity cannot go from {} to {}", current, new)


def _merchant_categories(
    series: Iterable[RecurringSeries], rows: Iterable[LedgerRow]
) -> dict[int, int | None]:
    """Return the category most of each series' charges carry.

    A split charge's category is that of its largest part, the first of equals.
    """
    largest: dict[int, LedgerRow] = {}
    for row in rows:
        held = largest.get(row.id)
        if held is None or abs(row.amount_minor) > abs(held.amount_minor):
            largest[row.id] = row
    categories = {key: row.category_id for key, row in largest.items()}
    found: dict[int, int | None] = {}
    for each in series:
        counts = Counter(categories[i] for i in each.charge_ids)
        found[each.merchant_id] = min(
            counts, key=lambda c: (-counts[c], c is None, c or 0)
        )
    return found


async def _detect(
    session: AsyncSession, filter: MetricFilter, targets: Mapping[int, int]
) -> list[Opportunity]:
    repository = HouseholdRepository(session, filter.household_id)
    as_of = filter.date_to or date.today()
    # Recurrence and trends need the months before the range too.
    history = replace(filter, date_from=None, date_to=as_of)
    earlier = await ledger_rows(session, history)
    series = await recurring_series(session, history, as_of=as_of)
    categories = {row.id: row for row in await repository.list(Category)}
    merchant_categories = _merchant_categories(series, earlier)
    top_slugs = {
        merchant: categories[categories[category].parent_id or category].slug
        for merchant, category in merchant_categories.items()
        if category is not None
    }
    # A household needs both its power and its water.
    services = {
        merchant: category
        for merchant, category in merchant_categories.items()
        if top_slugs.get(merchant) not in _BILLS
    }
    names = {row.id: row.name for row in categories.values()}
    infos = {
        row.id: CategoryInfo(row.name, row.kind == "discretionary")
        for row in categories.values()
    }
    accounts = {row.id: row.display_name for row in await repository.list(Account)}
    in_range = await ledger_rows(session, filter)
    charges: list[Opportunity] = []
    if in_range:
        first = filter.date_from or in_range[0].on
        last = filter.date_to or in_range[-1].on
        charges = interest_and_fees(in_range, accounts, days=(last - first).days + 1)
    return [
        *unused_subscriptions(series, top_slugs),
        *duplicated_services(series, services),
        *creep(earlier, names, as_of=as_of),
        *discretionary_overspend(earlier, infos, targets, as_of=as_of),
        *charges,
        *price_increases(series),
    ]


async def _stored(
    session: AsyncSession, household_id: int
) -> Sequence[SavingsOpportunity]:
    statement = (
        select(SavingsOpportunity)
        .where(SavingsOpportunity.household_id == household_id)
        .order_by(SavingsOpportunity.id)
        # An upsert writes past the rows the session already holds.
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).all()


def _value(row: SavingsOpportunity) -> Opportunity:
    # The table's checks keep the strings within the literals.
    kind: Any = row.type
    uncertainty: Any = row.uncertainty
    status: Any = row.status
    return Opportunity(
        type=kind,
        key=row.key,
        title=row.title,
        evidence_transaction_ids=tuple(row.evidence_transaction_ids),
        est_annual_effect_minor=row.est_annual_effect_minor,
        assumptions=row.assumptions,
        uncertainty=uncertainty,
        id=row.id,
        status=status,
        status_note=row.status_note,
        counted=row.counted,
    )


async def _recount(session: AsyncSession, household_id: int) -> None:
    rows = {row.id: row for row in await _stored(session, household_id)}
    for each in rank(_value(row) for row in rows.values()):
        rows[each.id].counted = each.counted
    await session.flush()


async def detect_savings(
    session: AsyncSession, filter: MetricFilter, targets: Mapping[int, int]
) -> None:
    """Refresh the household's opportunities from what *filter* selects.

    Recurring charges and trends are read from all history up to ``date_to``,
    today if it is open; interest and fees from the range alone. A row's status
    and note are kept. A row still `proposed` that is no longer detected is
    removed. The caller's transaction commits.
    """
    household_id = filter.household_id
    found = await _detect(session, filter, targets)
    await upsert(
        session,
        SavingsOpportunity,
        [
            {
                "household_id": household_id,
                "type": each.type,
                "key": each.key,
                "title": each.title,
                "evidence_transaction_ids": list(each.evidence_transaction_ids),
                "est_annual_effect_minor": each.est_annual_effect_minor,
                "assumptions": each.assumptions,
                "uncertainty": each.uncertainty,
            }
            for each in found
        ],
        key=("household_id", "type", "key"),
        fields=(
            "title",
            "evidence_transaction_ids",
            "est_annual_effect_minor",
            "assumptions",
            "uncertainty",
        ),
        actor=_ACTOR,
    )
    detected = {(each.type, each.key) for each in found}
    for row in await _stored(session, household_id):
        if row.status == "proposed" and (row.type, row.key) not in detected:
            await session.delete(row)
    await session.flush()
    await _recount(session, household_id)


async def ranked_opportunities(
    session: AsyncSession, household_id: int
) -> tuple[list[Opportunity], int]:
    """Return the household's opportunities as `rank` orders them, and the total."""
    ranked = rank(_value(row) for row in await _stored(session, household_id))
    return ranked, counted_total(ranked)


async def set_status(
    session: AsyncSession,
    household_id: int,
    opportunity_id: int,
    status: Status,
    note: str | None,
) -> None:
    """Move an opportunity to *status*, with an audit event.

    Raises:
        OpportunityNotFound: the household has no such opportunity.
        InvalidTransition: the move is not allowed; nothing changes.
    """
    repository = HouseholdRepository(session, household_id)
    row = await repository.get(SavingsOpportunity, opportunity_id)
    if row is None:
        raise OpportunityNotFound("no opportunity has id {}", opportunity_id)
    check_move(row.status, status)
    before = {"status": row.status, "status_note": row.status_note}
    row.status = status
    row.status_note = note
    record_event(
        session,
        household_id,
        actor="user",
        entity_type=_ENTITY,
        entity_id=row.id,
        before=before,
        after={"status": status, "status_note": note},
        reason=note,
    )
    await session.flush()
    await _recount(session, household_id)
