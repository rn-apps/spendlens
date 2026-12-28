"""Matching runs: the links, types and audit events they write."""

from datetime import date
from decimal import Decimal

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_household,
    make_transaction,
    make_transfer_link,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    AuditEvent,
    Household,
    Transaction,
    TransferLink,
)
from spendlens_api.ledger.transfers import Pair, run_matching

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Books:
    """A household with a checking account, a card and a savings account."""

    household: Household
    checking: Account
    card: Account
    savings: Account

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def setup(self) -> Books:
        self.household = await make_household(self.session)
        self.checking, self.card, self.savings = [
            await make_account(
                self.session, self.household, account_type=kind, last4=last4
            )
            for kind, last4 in (
                ("checking", "1111"),
                ("credit_card", "2222"),
                ("savings", "3333"),
            )
        ]
        return self

    async def row(
        self,
        account: Account,
        amount_minor: int,
        transaction_type: str = "other",
        day: date = date(2026, 1, 15),
        status: str = "posted",
    ) -> Transaction:
        return await make_transaction(
            self.session,
            account,
            amount_minor=amount_minor,
            transaction_type=transaction_type,
            txn_date=day,
            status=status,
        )

    async def debit(self, amount_minor: int = -5000, **values: object) -> Transaction:
        return await self.row(self.checking, amount_minor, **values)  # pyright: ignore[reportArgumentType] - passthrough

    async def payment(self, amount_minor: int = 5000, **values: object) -> Transaction:
        values = {"transaction_type": "card_payment"} | values
        return await self.row(self.card, amount_minor, **values)  # pyright: ignore[reportArgumentType] - passthrough

    async def run(self) -> list[Pair]:
        return await run_matching(self.session, self.household.id)

    async def links(self) -> list[TransferLink]:
        found = await self.session.scalars(
            select(TransferLink).order_by(TransferLink.id)
        )
        return list(found)


@pytest_asyncio.fixture
async def books(session: AsyncSession) -> Books:
    return await Books(session).setup()


async def test_match_creates_link_and_sets_both_types_to_card_payment(books: Books):
    debit, credit = await books.debit(), await books.payment()

    assert await books.run() == [Pair(debit.id, credit.id)]

    (link,) = await books.links()
    assert (link.outflow_txn_id, link.inflow_txn_id) == (debit.id, credit.id)
    assert (link.match_method, link.confidence) == ("auto", Decimal(1))
    assert link.household_id == books.household.id
    await books.session.refresh(debit)
    await books.session.refresh(credit)
    assert (debit.transaction_type, credit.transaction_type) == (
        "card_payment",
        "card_payment",
    )
    (event,) = await books.session.scalars(select(AuditEvent))
    assert (event.entity_type, event.entity_id) == ("transfer_link", link.id)


async def test_match_twice_creates_one_link(books: Books):
    await books.debit()
    await books.payment()

    await books.run()

    assert await books.run() == []
    assert len(await books.links()) == 1


async def test_match_ignores_rows_already_linked(books: Books):
    linked = await books.debit()
    other = await books.payment()
    await make_transfer_link(books.session, linked, other)
    debit, credit = await books.debit(), await books.payment()

    assert await books.run() == [Pair(debit.id, credit.id)]
    assert len(await books.links()) == 2


async def test_match_never_pairs_across_households(books: Books, session: AsyncSession):
    other = await Books(session).setup()
    debit = await books.debit()
    await other.payment()

    assert await books.run() == []
    assert await other.run() == []
    assert await books.links() == []
    assert debit.transaction_type == "other"


async def test_match_ignores_rows_awaiting_review(books: Books):
    await books.debit(status="review")
    await books.payment()

    assert await books.run() == []


async def test_match_debit_typed_by_parser_pairs_only_its_own_kind(books: Books):
    # Typed as a card payment, so the savings credit is no candidate.
    debit = await books.debit(transaction_type="card_payment")
    credit = await books.payment()
    await books.row(books.savings, 5000)
    # Typed as a transfer, so the card credit is no candidate.
    moved = await books.debit(-700, transaction_type="transfer")
    arrived = await books.row(books.savings, 700, "transfer")
    await books.payment(700)

    assert await books.run() == [
        Pair(debit.id, credit.id),
        Pair(moved.id, arrived.id),
    ]


async def test_match_never_changes_a_type_set_by_hand(books: Books):
    manual = {"type_source": "manual"}
    await make_transaction(
        books.session,
        books.checking,
        amount_minor=-5000,
        transaction_type="other",
        details=manual,
    )
    await books.payment()
    debit = await books.row(books.checking, -70)
    credit = await make_transaction(
        books.session,
        books.savings,
        amount_minor=70,
        transaction_type="card_payment",
        details=manual,
    )

    assert await books.run() == []
    assert await books.links() == []
    await books.session.refresh(debit)
    await books.session.refresh(credit)
    assert (debit.transaction_type, credit.transaction_type) == (
        "other",
        "card_payment",
    )
