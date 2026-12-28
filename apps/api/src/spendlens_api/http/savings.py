"""The savings opportunities, detecting them again and moving their status."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter
from rn_forge.web.models import WireModel

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.savings import (
    ALLOWED_MOVES,
    OpportunityType,
    Status,
    Uncertainty,
    detect_savings,
    ranked_opportunities,
    set_status,
)
from spendlens_api.db.models import Household
from spendlens_api.http.dependencies import CurrentHousehold, Id, Session

__all__ = ["router"]

router = APIRouter(prefix="/v1/savings", tags=["savings"])


class SavingsItem(WireModel):
    """One way to save.

    ``transactionIds`` are its evidence, ``counted`` says whether its effect is
    in the total and ``moves`` are the statuses it may take next.
    """

    id: int
    type: OpportunityType
    title: str
    status: Status
    status_note: str | None
    moves: list[Status]
    est_annual_effect_minor: int
    assumptions: str
    uncertainty: Uncertainty
    counted: bool
    transaction_ids: list[int]


class SavingsList(WireModel):
    """The opportunities, largest effect first, and the counted total per year."""

    currency: str
    total_minor: int
    items: list[SavingsItem]


class StatusChange(WireModel):
    """The status to move to, and why."""

    status: Status
    note: str | None = None


async def _listed(session: Session, household: Household) -> SavingsList:
    ranked, total = await ranked_opportunities(session, household.id)
    return SavingsList(
        currency=household.home_currency,
        total_minor=total,
        items=[
            SavingsItem(
                id=each.id,
                type=each.type,
                title=each.title,
                status=each.status,
                status_note=each.status_note,
                moves=list(ALLOWED_MOVES[each.status]),
                est_annual_effect_minor=each.est_annual_effect_minor,
                assumptions=each.assumptions,
                uncertainty=each.uncertainty,
                counted=each.counted,
                transaction_ids=list(each.evidence_transaction_ids),
            )
            for each in ranked
        ],
    )


@router.get("", operation_id="listSavings")
async def list_savings(household: CurrentHousehold, session: Session) -> SavingsList:
    """List the stored opportunities."""
    return await _listed(session, household)


@router.post("/refresh", operation_id="refreshSavings")
async def refresh_savings(household: CurrentHousehold, session: Session) -> SavingsList:
    """Detect again over the last twelve months, with no targets."""
    today = date.today()
    period = MetricFilter(
        household_id=household.id,
        date_from=today - timedelta(days=364),
        date_to=today,
    )
    await detect_savings(session, period, {})
    return await _listed(session, household)


@router.patch("/{opportunity_id}", operation_id="updateSaving")
async def update_saving(
    opportunity_id: Id,
    body: StatusChange,
    household: CurrentHousehold,
    session: Session,
) -> SavingsList:
    """Move an opportunity to another status."""
    await set_status(session, household.id, opportunity_id, body.status, body.note)
    return await _listed(session, household)
