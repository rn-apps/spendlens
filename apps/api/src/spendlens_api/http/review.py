"""The review queue and resolving reconciliation exceptions."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import StringConstraints
from rn_forge.web.models import WireModel

from spendlens_api.db.models import ReconciliationException
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.http.dependencies import CurrentHousehold, Id, Session
from spendlens_api.http.transactions import Transaction
from spendlens_api.ledger import queries
from spendlens_api.ledger.reconcile import resolve_exception
from spendlens_api.ledger.review import ReviewKind

__all__ = ["ReconciliationItem", "router"]

router = APIRouter(prefix="/v1")


class ReconciliationItem(WireModel):
    """A statement figure the imported rows disagree with."""

    id: int
    statement_id: int
    account_id: int
    account_name: str
    period_start: date
    period_end: date
    term: str
    expected_minor: int
    actual_minor: int
    status: str
    resolution_note: str | None


class ReviewItem(WireModel):
    """One open item.

    An ``unclassified`` item is a merchant's group: ``rowCount`` and
    ``totalMinor`` cover all its rows and ``transactions`` holds the newest.
    """

    key: str
    kind: ReviewKind
    reason: str
    transactions: list[Transaction]
    merchant_id: int | None
    merchant_name: str | None
    row_count: int | None
    total_minor: int | None
    exception: ReconciliationItem | None


class Review(WireModel):
    """The open items, with how many there are of every kind."""

    currency: str
    counts: dict[ReviewKind, int]
    items: list[ReviewItem]


class Resolution(WireModel):
    """Why the difference is accepted."""

    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ResolvedException(WireModel):
    """The exception as it now is."""

    id: int
    status: str
    resolution_note: str | None


@router.get("/review", operation_id="getReview", tags=["review"])
async def get_review(
    household: CurrentHousehold,
    session: Session,
    kind: Annotated[ReviewKind | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="Items per kind.")] = 50,
) -> Review:
    """List what needs a person."""
    queue = await queries.review_queue(session, household.id, kind, limit)
    return Review(
        currency=household.home_currency,
        counts=queue.counts,
        items=[ReviewItem.model_validate(item) for item in queue.items],
    )


@router.post(
    "/exceptions/{exception_id}/resolve",
    operation_id="resolveException",
    tags=["review"],
)
async def resolve(
    exception_id: Id,
    body: Resolution,
    household: CurrentHousehold,
    session: Session,
) -> ResolvedException:
    """Accept an open exception's difference, saying why."""
    await resolve_exception(session, household.id, exception_id, body.note)
    repository = HouseholdRepository(session, household.id)
    row = await repository.get(ReconciliationException, exception_id)
    return ResolvedException.model_validate(row)
