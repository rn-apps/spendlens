"""`spendlens process`, and `spendlens import` running it."""

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio
from factories import make_account, make_household
from sqlalchemy import select

from spendlens_api.cli import main
from spendlens_api.db.models import Transaction
from spendlens_api.ingest.storage import init_key

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

CSV = Path(__file__).parent / "fixtures" / "chase" / "card-2026-10.csv"


@pytest_asyncio.fixture
async def account(cli_database, session, tmp_path, monkeypatch):
    init_key(tmp_path / "key")
    monkeypatch.setenv("SPENDLENS_STORAGE_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("SPENDLENS_KEY_FILE", str(tmp_path / "key"))
    household = await make_household(session)
    account = await make_account(session, household, institution="chase", last4="1234")
    await session.commit()
    return account


async def _merchants(session) -> list[int | None]:
    found = (await session.scalars(select(Transaction.merchant_id))).all()
    await session.commit()
    return list(found)


async def test_import_processes_the_household(session, account):
    args = ["import", str(CSV), "--account", str(account.id)]

    assert await asyncio.to_thread(main, args) == 0

    merchants = await _merchants(session)
    assert len(merchants) == 9
    assert all(merchants)


async def test_import_without_processing_leaves_rows_for_process(
    session, account, capsys: pytest.CaptureFixture[str]
):
    args = ["import", str(CSV), "--account", str(account.id), "--no-process"]
    assert await asyncio.to_thread(main, args) == 0
    assert not any(await _merchants(session))
    capsys.readouterr()

    assert await asyncio.to_thread(main, ["process"]) == 0

    assert all(await _merchants(session))
    out = capsys.readouterr().out
    assert "linked: 0" in out
    assert "open exceptions: 0" in out
    assert "unclassified: " in out
