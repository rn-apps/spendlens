"""The database dependencies the ledger builds on are installed."""

import importlib

import pytest


@pytest.mark.parametrize("name", ["rn_forge.sqlalchemy", "asyncpg", "alembic"])
def test_database_dependencies_import(name: str) -> None:
    assert importlib.import_module(name) is not None
