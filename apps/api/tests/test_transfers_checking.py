"""Pairing transfers between checking accounts."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from test_transfers_card import movement
from test_transfers_run import Books

from spendlens_api.ledger.transfers import Pair, match_transfers

FROM, TO = 1, 3


def test_transfer_pairs_two_checking_accounts_equal_amount_within_five_days():
    debits = [movement(1, FROM, -5000)]

    assert match_transfers(debits, [movement(2, TO, 5000, days=-5)]) == [Pair(1, 2)]


def test_transfer_same_account_is_not_paired():
    assert match_transfers([movement(1, FROM, -5000)], [movement(2, FROM, 5000)]) == []


def test_transfer_ambiguous_is_not_paired():
    credits = [movement(2, TO, 5000), movement(4, TO, 5000, days=1)]

    assert match_transfers([movement(1, FROM, -5000)], credits) == []


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_transfer_sets_both_types_to_transfer(session: AsyncSession):
    books = await Books(session).setup()
    debit = await books.debit()
    credit = await books.row(books.savings, 5000)
    lone = await books.debit(-999)

    assert await books.run() == [Pair(debit.id, credit.id)]

    for row in (debit, credit, lone):
        await session.refresh(row)
    assert [row.transaction_type for row in (debit, credit, lone)] == [
        "transfer",
        "transfer",
        "other",
    ]


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_transfer_pairing_leaves_card_pairs_unchanged(session: AsyncSession):
    books = await Books(session).setup()
    card_debit, card_credit = await books.debit(-700), await books.payment(700)
    torn = await books.debit()
    payment = await books.payment()
    deposit = await books.row(books.savings, 5000)

    assert await books.run() == [Pair(card_debit.id, card_credit.id)]

    for row in (torn, payment, deposit):
        await session.refresh(row)
    assert [row.transaction_type for row in (torn, payment, deposit)] == [
        "other",
        "card_payment",
        "other",
    ]
