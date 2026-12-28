"""`spendlens reconcile`."""

import asyncio
from datetime import date
from typing import Any

import pytest
import pytest_asyncio
from factories import make_account, make_household, make_statement, make_transaction
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.cli import main

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def ledger(cli_database: PostgresSchema, session: AsyncSession) -> None:
    """Two card accounts: one reconciled, one off by a cent, and a loose row."""
    household = await make_household(session)
    for last4, purchases in (("1111", 1000), ("2222", 1001)):
        account = await make_account(session, household, last4=last4)
        summary: dict[str, Any] = {
            "opening_balance": 0,
            "purchases": purchases,
            "closing_balance": purchases,
        }
        statement = await make_statement(session, account, summary=summary)
        await make_transaction(session, account, statement_id=statement.id)
        if last4 == "2222":
            await make_transaction(
                session, account, txn_date=None, posting_date=date(2026, 3, 1)
            )
    await session.commit()


async def _run(capsys: pytest.CaptureFixture[str], *args: str) -> list[str]:
    assert await asyncio.to_thread(main, ["reconcile", *args]) == 0
    return capsys.readouterr().out.splitlines()


def _line(lines: list[str], *parts: str) -> str:
    (found,) = [line for line in lines if all(part in line for part in parts)]
    return found


@pytest.mark.usefixtures("ledger")
async def test_reconcile_command_lists_each_statement_with_state(
    capsys: pytest.CaptureFixture[str],
):
    lines = await _run(capsys)

    period = "2026-01-01 to 2026-01-31"
    good = _line(lines, "│", "1111", period)
    bad = _line(lines, "│", "2222", period)
    assert [cell.strip() for cell in good.split("│")[1:-1]] == [
        "1111",
        period,
        "reconciled",
        "0",
    ]
    assert [cell.strip() for cell in bad.split("│")[1:-1]] == [
        "2222",
        period,
        "exception",
        "1",
    ]


@pytest.mark.usefixtures("ledger")
async def test_reconcile_command_lists_open_exceptions_below_table(
    capsys: pytest.CaptureFixture[str],
):
    lines = await _run(capsys)

    found = _line(lines, "purchases")
    assert found == (
        "2222 2026-01-01 to 2026-01-31 purchases: "
        "expected 10.01, actual 10.00, difference -0.01"
    )
    assert lines.index(found) > lines.index(_line(lines, "2222", "exception"))


@pytest.mark.usefixtures("ledger")
async def test_reconcile_command_reports_unassigned_count(
    capsys: pytest.CaptureFixture[str],
):
    assert "unassigned rows: 1" in await _run(capsys)


@pytest.mark.usefixtures("ledger")
async def test_reconcile_command_account_filter(capsys: pytest.CaptureFixture[str]):
    lines = await _run(capsys, "--account", "1111")

    assert _line(lines, "1111", "reconciled")
    assert not [line for line in lines if "2222" in line or "purchases" in line]
    assert "unassigned rows: 0" in lines

    assert await asyncio.to_thread(main, ["reconcile", "--account", "9999"]) != 0
    assert "9999" in capsys.readouterr().err
