"""Statements, where each stands and the months that have none."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter
from rn_forge.web.models import WireModel

from spendlens_api.http.dependencies import CurrentHousehold, Session
from spendlens_api.http.review import ReconciliationItem
from spendlens_api.ledger import queries
from spendlens_api.ledger.reconcile import State

__all__ = ["router"]

router = APIRouter(prefix="/v1/statements", tags=["statements"])


class Statement(WireModel):
    """One statement period of an account."""

    id: int
    account_id: int
    account_name: str
    period_start: date
    period_end: date
    state: State
    opening_balance_minor: int | None
    closing_balance_minor: int | None
    exceptions: list[ReconciliationItem]


class StatementList(WireModel):
    """Every statement, by account and period."""

    currency: str
    items: list[Statement]


class CoverageMonth(WireModel):
    """A month, as ``YYYY-MM``, and whether a statement ends in it."""

    month: str
    covered: bool


class AccountCoverage(WireModel):
    """One account's months."""

    account_id: int
    account_name: str
    months: list[CoverageMonth]


class Coverage(WireModel):
    """Every account's months."""

    items: list[AccountCoverage]


@router.get("", operation_id="listStatements")
async def list_statements(
    household: CurrentHousehold, session: Session
) -> StatementList:
    """List the statements with their exceptions."""
    rows = await queries.statements(session, household.id)
    return StatementList(
        currency=household.home_currency,
        items=[Statement.model_validate(row) for row in rows],
    )


@router.get("/coverage", operation_id="getStatementCoverage")
async def get_coverage(household: CurrentHousehold, session: Session) -> Coverage:
    """List each account's months with and without a statement."""
    rows = await queries.statement_coverage(session, household.id)
    return Coverage(items=[AccountCoverage.model_validate(row) for row in rows])
