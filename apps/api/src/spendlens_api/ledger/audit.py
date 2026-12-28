"""Recording who changed what in the ledger."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import AuditEvent
from spendlens_api.db.repository import HouseholdRepository

__all__ = ["record_event"]


def record_event(
    session: AsyncSession,
    household_id: int,
    *,
    actor: str,
    entity_type: str,
    entity_id: int,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    reason: str | None,
) -> None:
    """Add one audit event to the session; the caller's transaction writes it."""
    HouseholdRepository(session, household_id).add(
        AuditEvent(
            household_id=household_id,
            actor=actor,
            entity_type=entity_type,
            entity_id=entity_id,
            before=before,
            after=after,
            reason=reason,
            occurred_at=datetime.now(UTC),
        )
    )
