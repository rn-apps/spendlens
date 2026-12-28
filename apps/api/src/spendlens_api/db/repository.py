"""Household-scoped access to the ledger."""

from __future__ import annotations

from collections.abc import Sequence

from rn_forge.commons.exceptions import AppException
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import HouseholdScoped

__all__ = ["HouseholdRepository", "OtherHousehold"]


class OtherHousehold(AppException):
    """A row does not belong to the repository's household."""


class HouseholdRepository:
    """Reads and adds rows of one household only."""

    def __init__(self, session: AsyncSession, household_id: int) -> None:
        """Scope every operation on *session* to *household_id*."""
        self._session = session
        self._household_id = household_id

    def _select[M: HouseholdScoped](self, model: type[M]) -> Select[M]:
        return select(model).where(model.household_id == self._household_id)

    async def list[M: HouseholdScoped](self, model: type[M]) -> Sequence[M]:
        """Return the household's rows of *model*, in id order."""
        statement = self._select(model).order_by(model.id)
        return (await self._session.scalars(statement)).all()

    async def get[M: HouseholdScoped](self, model: type[M], row_id: int) -> M | None:
        """Return the row with *row_id*, or ``None`` if the household has none."""
        statement = self._select(model).where(model.id == row_id)
        return (await self._session.scalars(statement)).one_or_none()

    def add(self, row: HouseholdScoped) -> None:
        """Add *row* to the session.

        Raises:
            OtherHousehold: *row*'s ``household_id`` is not this household.
        """
        if row.household_id != self._household_id:
            raise OtherHousehold(
                "Row belongs to household {}, not {}",
                row.household_id,
                self._household_id,
            )
        self._session.add(row)
