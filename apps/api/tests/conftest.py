"""Shared fixtures: a migrated per-test PostgreSQL schema and a session on it."""

import asyncio
from collections.abc import AsyncIterator
from functools import partial

import pytest
import pytest_asyncio
from rn_forge.sqlalchemy import create_postgres_engine
from rn_forge.sqlalchemy.migrate import run_migrations
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy.ext.asyncio import AsyncSession

pytest_plugins = ["rn_forge.sqlalchemy.testing"]


@pytest_asyncio.fixture
async def migrated(postgres_schema: PostgresSchema) -> PostgresSchema:
    """The test's schema, upgraded to the head revision."""
    await asyncio.to_thread(
        run_migrations,
        "spendlens_api:migrations",
        postgres_schema.url,
        schema=postgres_schema.name,
    )
    return postgres_schema


@pytest_asyncio.fixture
async def session(migrated: PostgresSchema) -> AsyncIterator[AsyncSession]:
    """A session on the migrated schema."""
    async with AsyncSession(migrated.engine, expire_on_commit=False) as open_session:
        yield open_session


@pytest.fixture
def cli_database(
    migrated: PostgresSchema, monkeypatch: pytest.MonkeyPatch
) -> PostgresSchema:
    """Point the CLI's database sessions at the test's migrated schema."""
    monkeypatch.setenv("SPENDLENS_DATABASE_URL", migrated.url)
    # Keeps the console from wrapping the messages and rows the tests read.
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.setattr(
        "spendlens_api.db.session.create_postgres_engine",
        partial(create_postgres_engine, search_path=migrated.name),
    )
    return migrated
