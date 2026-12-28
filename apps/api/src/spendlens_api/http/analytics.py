"""The metrics and findings, each over the shared filter."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import Field
from rn_forge.web.models import WireModel

from spendlens_api.analytics.anomalies import fees_and_interest, spikes
from spendlens_api.analytics.metrics import (
    Dimension,
    Measure,
    TrendDimension,
    breakdown,
    monthly_totals,
    trend,
)
from spendlens_api.analytics.recurring import Cadence, recurring_series
from spendlens_api.http.dependencies import CurrentHousehold, Filter, Session
from spendlens_api.ledger import queries

__all__ = ["router"]

router = APIRouter(prefix="/v1/analytics", tags=["analytics"])


class Metrics(WireModel):
    """Every metric of one period.

    ``reviewCount`` is the suspected duplicates left out; ``otherCount`` and
    ``otherOutflowMinor`` are the rows of type ``other``, which no metric reads.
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


class Period(WireModel):
    """A first and a last day, both included."""

    date_from: date = Field(serialization_alias="from")
    date_to: date = Field(serialization_alias="to")


class Summary(WireModel):
    """The period and the one it is compared with.

    ``previous`` and ``previousPeriod`` are null when the filter has no ``from``
    or no ``to``.
    """

    currency: str
    current: Metrics
    previous: Metrics | None
    previous_period: Period | None


class BreakdownRow(WireModel):
    """One key: a row id, the first day of a month, or null for none."""

    key: int | date | None
    label: str
    amount_minor: int


class Breakdown(WireModel):
    """Spend by one dimension, largest first."""

    currency: str
    items: list[BreakdownRow]


class ChangeRow(WireModel):
    """One key's spend, with the previous period's and the difference."""

    key: int | None
    label: str
    amount_minor: int
    previous_minor: int | None
    difference_minor: int | None


class Changes(WireModel):
    """Spend by one dimension against the previous period.

    ``previousPeriod`` and every previous amount and difference are null when
    the filter has no ``from`` or no ``to``. ``movers`` is empty and
    ``restDifferenceMinor`` null unless movers were asked for.
    """

    currency: str
    previous_period: Period | None
    items: list[ChangeRow]
    movers: list[ChangeRow]
    rest_difference_minor: int | None


class TrendRow(WireModel):
    """One key in one month."""

    month: date
    key: int | date | None
    label: str
    amount_minor: int


class Trend(WireModel):
    """Spend by month and one dimension."""

    currency: str
    items: list[TrendRow]


class PacePoint(WireModel):
    """The net spend of a period up to the end of one of its days."""

    date: date
    amount_minor: int


class Pace(WireModel):
    """Cumulative net spend by day.

    ``previous`` is null when the filter has no ``from`` or no ``to``.
    """

    currency: str
    current: list[PacePoint]
    previous: list[PacePoint] | None


class MonthRow(WireModel):
    """One calendar month, named by its first day."""

    month: date
    net_spend_minor: int
    income_minor: int


class Monthly(WireModel):
    """Net spend and income of 12 months, oldest first."""

    currency: str
    items: list[MonthRow]


class StepUp(WireModel):
    """A price rise that held."""

    old_amount_minor: int
    new_amount_minor: int
    first_transaction_id_at_new_amount: int


class Series(WireModel):
    """One merchant's recurring charge."""

    merchant_id: int
    merchant_name: str
    cadence: Cadence
    transaction_ids: list[int]
    last_billed: date
    typical_amount_minor: int
    annual_cost_minor: int
    active: bool
    step_up: StepUp | None


class Recurring(WireModel):
    """The recurring charges, costliest per year first."""

    currency: str
    items: list[Series]


class Spike(WireModel):
    """A month in which one category's net spend jumped."""

    category_id: int | None
    month: date
    current_minor: int
    baseline_minor: int
    transaction_ids: list[int]


class Spikes(WireModel):
    """The spikes, by month."""

    currency: str
    items: list[Spike]


class ChargeTotal(WireModel):
    """Fees or interest of one account or one month."""

    transaction_type: str
    key: int | date | None
    label: str
    amount_minor: int
    transaction_ids: list[int]


class Fees(WireModel):
    """Fees and interest, in total, by account and by month."""

    currency: str
    fee_minor: int
    interest_minor: int
    by_account: list[ChargeTotal]
    by_month: list[ChargeTotal]
    transaction_ids: list[int]


@router.get("/summary", operation_id="getSummary")
async def get_summary(
    household: CurrentHousehold, session: Session, criteria: Filter
) -> Summary:
    """Return every metric, with the previous period's."""
    current, previous = await queries.period_summaries(session, criteria)
    return Summary(
        currency=household.home_currency,
        current=Metrics.model_validate(current),
        previous=None if previous is None else Metrics.model_validate(previous.summary),
        previous_period=None
        if previous is None
        else Period(date_from=previous.date_from, date_to=previous.date_to),
    )


@router.get("/breakdown", operation_id="getBreakdown")
async def get_breakdown(
    household: CurrentHousehold,
    session: Session,
    criteria: Filter,
    dimension: Annotated[Dimension, Query()],
    measure: Annotated[Measure, Query()],
) -> Breakdown:
    """Return gross or net spend by one dimension."""
    rows = await breakdown(session, criteria, dimension, measure)
    return Breakdown(
        currency=household.home_currency,
        items=[BreakdownRow.model_validate(row) for row in rows],
    )


@router.get("/changes", operation_id="getChanges")
async def get_changes(
    household: CurrentHousehold,
    session: Session,
    criteria: Filter,
    dimension: Annotated[TrendDimension, Query()],
    measure: Annotated[Measure, Query()],
    movers: Annotated[int | None, Query(ge=1, le=50)] = None,
) -> Changes:
    """Return spend by one dimension, with its change from the previous period."""
    found = await queries.period_changes(
        session, criteria, dimension, measure, movers=movers
    )
    return Changes(
        currency=household.home_currency,
        previous_period=None
        if found.previous_from is None or found.previous_to is None
        else Period(date_from=found.previous_from, date_to=found.previous_to),
        items=[ChangeRow.model_validate(row) for row in found.items],
        movers=[ChangeRow.model_validate(row) for row in found.movers],
        rest_difference_minor=found.rest_difference_minor,
    )


@router.get("/trend", operation_id="getTrend")
async def get_trend(
    household: CurrentHousehold,
    session: Session,
    criteria: Filter,
    dimension: Annotated[TrendDimension, Query()],
    measure: Annotated[Measure, Query()],
) -> Trend:
    """Return gross or net spend by month and one dimension."""
    rows = await trend(session, criteria, dimension, measure)
    return Trend(
        currency=household.home_currency,
        items=[TrendRow.model_validate(row) for row in rows],
    )


@router.get("/pace", operation_id="getPace")
async def get_pace(
    household: CurrentHousehold, session: Session, criteria: Filter
) -> Pace:
    """Return cumulative net spend by day, with the previous period's."""
    found = await queries.pace(session, criteria)
    return Pace(
        currency=household.home_currency,
        current=[PacePoint.model_validate(point) for point in found.current],
        previous=None
        if found.previous is None
        else [PacePoint.model_validate(point) for point in found.previous],
    )


@router.get("/monthly", operation_id="getMonthly")
async def get_monthly(
    household: CurrentHousehold, session: Session, criteria: Filter
) -> Monthly:
    """Return net spend and income of the 12 months that end with ``to``'s.

    ``from`` is ignored. Without ``to`` the last month is the current one.
    """
    found = await monthly_totals(session, criteria, as_of=date.today())
    return Monthly(
        currency=household.home_currency,
        items=[MonthRow.model_validate(row) for row in found],
    )


@router.get("/recurring", operation_id="listRecurring")
async def list_recurring(
    household: CurrentHousehold, session: Session, criteria: Filter
) -> Recurring:
    """Return the recurring charges, judged active as of today."""
    found = await recurring_series(session, criteria, as_of=date.today())
    return Recurring(
        currency=household.home_currency,
        items=[
            Series(
                merchant_id=series.merchant_id,
                merchant_name=series.merchant_name,
                cadence=series.cadence,
                transaction_ids=list(series.charge_ids),
                last_billed=series.last_billed,
                typical_amount_minor=series.typical_amount_minor,
                annual_cost_minor=series.annual_cost_minor,
                active=series.active,
                step_up=None
                if series.step_up is None
                else StepUp(
                    old_amount_minor=series.step_up.old_amount_minor,
                    new_amount_minor=series.step_up.new_amount_minor,
                    first_transaction_id_at_new_amount=(
                        series.step_up.first_charge_id_at_new_amount
                    ),
                ),
            )
            for series in found
        ],
    )


@router.get("/spikes", operation_id="listSpikes")
async def list_spikes(
    household: CurrentHousehold, session: Session, criteria: Filter
) -> Spikes:
    """Return the months in which a category's spend jumped."""
    found = await spikes(session, criteria)
    return Spikes(
        currency=household.home_currency,
        items=[Spike.model_validate(spike) for spike in found],
    )


@router.get("/fees", operation_id="getFees")
async def get_fees(
    household: CurrentHousehold, session: Session, criteria: Filter
) -> Fees:
    """Return the fees and interest."""
    found = await fees_and_interest(session, criteria)
    return Fees(
        currency=household.home_currency,
        fee_minor=found.fee_minor,
        interest_minor=found.interest_minor,
        by_account=[ChargeTotal.model_validate(row) for row in found.by_account],
        by_month=[ChargeTotal.model_validate(row) for row in found.by_month],
        transaction_ids=list(found.transaction_ids),
    )
