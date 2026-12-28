"""Tests use pykit's per-test PostgreSQL schema, pointed at SpendLens's DSN."""

import tomllib
from pathlib import Path

import pytest
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import text

pytest_plugins = ["pytester"]

_PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def test_postgres_schema_skips_without_spendlens_dsn(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = tomllib.loads(_PYPROJECT.read_text())["tool"]["pytest"]["ini_options"]
    monkeypatch.delenv("SPENDLENS_TEST_POSTGRES_DSN", raising=False)
    pytester.makeini(
        "[pytest]\n"
        f"rn_forge_postgres_dsn_env = {options['rn_forge_postgres_dsn_env']}\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    pytester.makeconftest('pytest_plugins = ["rn_forge.sqlalchemy.testing"]')
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.asyncio
        async def test_uses_schema(postgres_schema):
            raise AssertionError("must be skipped")
        """
    )

    result = pytester.runpytest("-rs", "-p", "no:xdist")

    result.assert_outcomes(skipped=1)
    result.stdout.fnmatch_lines(["*SKIPPED*SPENDLENS_TEST_POSTGRES_DSN*"])


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_postgres_schema_connects(postgres_schema: PostgresSchema) -> None:
    async with postgres_schema.engine.connect() as connection:
        assert await connection.scalar(text("SELECT 1")) == 1
        schema = await connection.scalar(text("SELECT current_schema()"))
    assert schema == postgres_schema.name
