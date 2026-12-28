"""The steps that run over a household's ledger after rows arrive."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.ledger.classify import ClassifyResult, classify_household
from spendlens_api.ledger.merchants import assign_merchants

__all__ = ["process_household"]


async def process_household(session: AsyncSession, household_id: int) -> ClassifyResult:
    """Assign merchants, then classify. The caller's transaction commits."""
    await assign_merchants(session, household_id)
    return await classify_household(session, household_id)
