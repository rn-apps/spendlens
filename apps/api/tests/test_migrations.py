"""The embedded migrations and the `db upgrade` command."""

import asyncio

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from rn_forge.sqlalchemy.migrate import run_migrations
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import Connection, text

from spendlens_api import cli
from spendlens_api.db.models import Base

_SCRIPTS = "spendlens_api:migrations"


def _upgrade(schema: PostgresSchema) -> None:
    run_migrations(_SCRIPTS, schema.url, schema=schema.name)


async def _revision(schema: PostgresSchema) -> str:
    async with schema.engine.connect() as connection:
        return (
            await connection.scalars(text("SELECT version_num FROM alembic_version"))
        ).one()


def _script_directory() -> ScriptDirectory:
    config = Config()
    config.set_main_option("script_location", _SCRIPTS)
    return ScriptDirectory.from_config(config)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_db_upgrade_creates_alembic_version_table(
    postgres_schema: PostgresSchema,
) -> None:
    await asyncio.to_thread(_upgrade, postgres_schema)

    async with postgres_schema.engine.connect() as connection:
        found = await connection.scalar(
            text(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = :schema AND table_name = 'alembic_version'"
            ),
            {"schema": postgres_schema.name},
        )
    assert found == 1


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_db_upgrade_twice_changes_nothing(
    postgres_schema: PostgresSchema,
) -> None:
    await asyncio.to_thread(_upgrade, postgres_schema)
    first = await _revision(postgres_schema)

    await asyncio.to_thread(_upgrade, postgres_schema)

    assert await _revision(postgres_schema) == first
    assert first == _script_directory().get_current_head()


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_migrations_match_models(migrated: PostgresSchema) -> None:
    def differences(connection: Connection) -> list[object]:
        context = MigrationContext.configure(connection)
        return list(compare_metadata(context, Base.metadata))

    async with migrated.engine.connect() as connection:
        connection.dialect.default_schema_name = migrated.name
        assert await connection.run_sync(differences) == []


async def _names(schema: PostgresSchema, query: str, wanted: set[str]) -> set[str]:
    """Which of *wanted* the query finds in the test's schema."""
    async with schema.engine.connect() as connection:
        found = await connection.scalars(text(query), {"schema": schema.name})
        return wanted & set(found)


async def _tables(schema: PostgresSchema, wanted: set[str]) -> set[str]:
    return await _names(
        schema,
        "SELECT table_name FROM information_schema.tables WHERE table_schema = :schema",
        wanted,
    )


async def _functions(schema: PostgresSchema, wanted: set[str]) -> set[str]:
    return await _names(
        schema,
        "SELECT routine_name FROM information_schema.routines "
        "WHERE routine_schema = :schema",
        wanted,
    )


def _config(schema: PostgresSchema) -> Config:
    config = Config()
    config.set_main_option("script_location", _SCRIPTS)
    config.set_main_option("sqlalchemy.url", schema.url.replace("%", "%%"))
    # Without the schema Alembic would act on `public`.
    config.attributes = {"schema": schema.name, "configure_logger": False}
    return config


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_the_tags_migration_can_be_reversed(migrated: PostgresSchema) -> None:
    both = {"tags", "transaction_tags"}
    assert await _tables(migrated, both) == both

    await asyncio.to_thread(command.downgrade, _config(migrated), "0003")

    assert await _tables(migrated, both) == set()
    await asyncio.to_thread(_upgrade, migrated)
    assert await _tables(migrated, both) == both


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_the_allocations_migration_can_be_reversed(
    migrated: PostgresSchema,
) -> None:
    table = {"transaction_allocations"}
    function = {"transaction_allocations_add_up"}
    assert await _tables(migrated, table) == table
    assert await _functions(migrated, function) == function

    await asyncio.to_thread(command.downgrade, _config(migrated), "0004")

    assert await _tables(migrated, table) == set()
    assert await _functions(migrated, function) == set()
    await asyncio.to_thread(_upgrade, migrated)
    assert await _tables(migrated, table) == table
    assert await _functions(migrated, function) == function


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_the_allocation_tags_migration_can_be_reversed(
    migrated: PostgresSchema,
) -> None:
    table = {"allocation_tags"}
    assert await _tables(migrated, table) == table

    await asyncio.to_thread(command.downgrade, _config(migrated), "0005")

    assert await _tables(migrated, table) == set()
    await asyncio.to_thread(_upgrade, migrated)
    assert await _tables(migrated, table) == table


def test_upgrade_has_single_head() -> None:
    script = _script_directory()
    assert len(script.get_heads()) == 1
    assert len(script.get_bases()) == 1
    assert not [r for r in script.walk_revisions() if r.is_branch_point]


def test_db_command_lists_upgrade_in_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["db", "--help"]) == 0
    assert "upgrade" in capsys.readouterr().out


def test_db_upgrade_runs_embedded_migrations_on_configured_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        cli, "run_migrations", lambda scripts, url: calls.append((scripts, url))
    )
    monkeypatch.setenv("SPENDLENS_DATABASE_URL", "postgresql+asyncpg://db/example")

    assert cli.main(["db", "upgrade"]) == 0

    assert calls == [(_SCRIPTS, "postgresql+asyncpg://db/example")]
