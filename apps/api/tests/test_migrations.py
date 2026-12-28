"""The embedded migrations and the `db upgrade` command."""

import asyncio

import pytest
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
