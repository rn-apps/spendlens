"""What handlers receive: a session, the household and the shared filter."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import date
from typing import Annotated

from fastapi import Depends, Query, Request
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spendlens_api.analytics.filters import DateBasis, MetricFilter
from spendlens_api.config import Settings
from spendlens_api.db.models import Household
from spendlens_api.db.session import current_household

__all__ = [
    "CurrentHousehold",
    "Filter",
    "Id",
    "Session",
    "Sessions",
    "get_settings",
]

# A row id, within what the database column holds.
Id = Annotated[int, Field(ge=1, le=2**63 - 1)]


def get_settings(request: Request) -> Settings:
    """Return the settings the application was built with."""
    return request.app.state.settings


def _get_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    return request.app.state.sessions


Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(_get_sessions)]


async def _get_session(sessions: Sessions) -> AsyncGenerator[AsyncSession]:
    async with sessions() as session, session.begin():
        yield session


# Function scope commits a change before its response is sent.
Session = Annotated[AsyncSession, Depends(_get_session, scope="function")]


async def _get_household(session: Session) -> Household:
    return await current_household(session)


CurrentHousehold = Annotated[Household, Depends(_get_household)]


def _metric_filter(
    household: CurrentHousehold,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    date_basis: Annotated[DateBasis, Query(alias="dateBasis")] = "posting",
    account_id: Annotated[list[Id] | None, Query(alias="accountId")] = None,
    person_id: Annotated[list[Id] | None, Query(alias="personId")] = None,
    category_id: Annotated[list[Id] | None, Query(alias="categoryId")] = None,
    merchant_id: Annotated[list[Id] | None, Query(alias="merchantId")] = None,
    tag_id: Annotated[list[Id] | None, Query(alias="tagId")] = None,
) -> MetricFilter:
    return MetricFilter(
        household_id=household.id,
        date_from=date_from,
        date_to=date_to,
        date_basis=date_basis,
        account_ids=frozenset(account_id or ()),
        person_ids=frozenset(person_id or ()),
        category_ids=frozenset(category_id or ()),
        merchant_ids=frozenset(merchant_id or ()),
        tag_ids=frozenset(tag_id or ()),
    )


Filter = Annotated[MetricFilter, Depends(_metric_filter)]
