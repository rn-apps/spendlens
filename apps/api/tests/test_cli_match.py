"""`spendlens match`."""

import asyncio
from datetime import date

import pytest
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy.ext.asyncio import AsyncSession
from test_transfers_run import Books

from spendlens_api.cli import main

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def test_match_command_prints_counts_and_review_items(
    cli_database: PostgresSchema,
    session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
):
    books = await Books(session).setup()
    # One pair to link.
    await books.debit(-700)
    await books.payment(700)
    # Two debits for one payment.
    await books.debit()
    await books.debit(day=date(2026, 1, 16))
    await books.payment()
    # A payment with no debit, and one from before the checking records.
    await books.payment(123456)
    await books.payment(99, day=date(2025, 1, 1))
    await session.commit()

    assert await asyncio.to_thread(main, ["match"]) == 0

    assert capsys.readouterr().out.splitlines() == [
        "linked: 1",
        "ambiguous: 1",
        "unmatched: 1",
        (
            "ambiguous_transfer: 2026-01-15 -50.00 1111; 2026-01-15 50.00 2222; "
            "2026-01-16 -50.00 1111"
        ),
        "unmatched_card_payment: 2026-01-15 1,234.56 2222",
        "card payments not listed, no checking records for their date: 1",
    ]
