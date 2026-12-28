"""The session every command uses, and the household it works on."""

import pytest
from factories import make_household
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.config import load_settings
from spendlens_api.db.models import Household
from spendlens_api.db.session import (
    HouseholdUnavailable,
    current_household,
    session_scope,
)

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def _count(session: AsyncSession) -> int | None:
    return await session.scalar(select(func.count()).select_from(Household))


async def test_session_scope_commits_on_success(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    async with session_scope(load_settings()) as scoped:
        await make_household(scoped)

    assert await _count(session) == 1


async def test_session_scope_rolls_back_on_error(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    with pytest.raises(RuntimeError):
        async with session_scope(load_settings()) as scoped:
            await make_household(scoped)
            raise RuntimeError

    assert await _count(session) == 0


async def test_current_household_returns_the_only_row(session: AsyncSession) -> None:
    household = await make_household(session)

    assert (await current_household(session)).id == household.id


async def test_current_household_without_a_row_raises(session: AsyncSession) -> None:
    with pytest.raises(
        HouseholdUnavailable, match="run spendlens household init first"
    ):
        await current_household(session)


async def test_current_household_with_several_rows_raises(
    session: AsyncSession,
) -> None:
    await make_household(session)
    await make_household(session)

    with pytest.raises(HouseholdUnavailable, match="more than one household"):
        await current_household(session)
