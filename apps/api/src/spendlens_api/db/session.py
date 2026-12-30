"""The database session and household every command works with."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from rn_forge.commons.exceptions import AppException
from rn_forge.sqlalchemy import create_postgres_engine
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from spendlens_api.config import Settings
from spendlens_api.db.models import Household

__all__ = [
    "HouseholdUnavailable",
    "current_household",
    "session_scope",
    "without_jit",
]


class HouseholdUnavailable(AppException):
    """The database does not hold exactly one household."""


def without_jit(engine: AsyncEngine) -> AsyncEngine:
    """Turn PostgreSQL's JIT compilation off on every connection of *engine*.

    On a household's ledger, compiling a query takes longer than running it.
    """

    def configure(
        dialect: object, record: object, args: object, params: dict[str, Any]
    ) -> None:
        params["server_settings"] = params["server_settings"] | {"jit": "off"}

    event.listen(engine.sync_engine, "do_connect", configure)
    return engine


@asynccontextmanager
async def session_scope(settings: Settings) -> AsyncGenerator[AsyncSession]:
    """Yield a session in one transaction on the configured database.

    The transaction commits when the block ends and rolls back if it raises.
    """
    engine = without_jit(create_postgres_engine(settings.database_url))
    try:
        async with AsyncSession(engine) as session, session.begin():
            yield session
    finally:
        await engine.dispose()


async def current_household(session: AsyncSession) -> Household:
    """Return the only household.

    Raises:
        HouseholdUnavailable: there is none, or more than one.
    """
    households = (await session.scalars(select(Household).limit(2))).all()
    if not households:
        raise HouseholdUnavailable("run spendlens household init first")
    if len(households) > 1:
        raise HouseholdUnavailable("the database holds more than one household")
    return households[0]
