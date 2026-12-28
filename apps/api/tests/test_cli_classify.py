"""`spendlens classify`."""

import asyncio
from datetime import date

import pytest
import pytest_asyncio
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from test_classify_run import Books

from spendlens_api.cli import main
from spendlens_api.db.models import Merchant

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def books(session: AsyncSession) -> Books:
    return await Books(session).setup()


async def test_classify_command_prints_counts_by_source_and_unclassified(
    cli_database: PostgresSchema,
    books: Books,
    capsys: pytest.CaptureFixture[str],
):
    await books.row()
    await books.row(category_id=books.other.id, category_source="manual")
    row = await books.row(merchant_id=None, merchant="MADE UP STORE")
    await books.session.commit()

    assert await asyncio.to_thread(main, ["classify"]) == 0

    assert capsys.readouterr().out.splitlines() == [
        "manual: 1",
        "rule: 0",
        "merchant: 1",
        "suggestion: 0",
        "unclassified: 1",
    ]
    await books.session.refresh(row)
    assert row.merchant_id is not None


async def test_classify_command_dry_run_and_date_range(
    cli_database: PostgresSchema,
    books: Books,
    capsys: pytest.CaptureFixture[str],
):
    row = await books.row(merchant_id=None, merchant="MADE UP STORE")
    await books.row(txn_date=date(2025, 1, 1))
    await books.session.commit()

    arguments = ["classify", "--from", "2026-01-01", "--to", "2026-12-31"]
    assert await asyncio.to_thread(main, [*arguments, "--dry-run"]) == 0

    assert "unclassified: 1" in capsys.readouterr().out.splitlines()
    await books.session.refresh(row)
    assert row.merchant_id is None
    count = select(func.count()).select_from(Merchant)
    assert await books.session.scalar(count) == 1
