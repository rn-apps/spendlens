"""Reconciliation runs: exceptions, their history and unassigned rows."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from factories import make_account, make_household, make_statement, make_transaction
from rn_forge.commons.exceptions import AppException
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession
from test_chase_pdf import build_pdf, pages
from test_import import Ledger

from spendlens_api.db.models import (
    Account,
    AuditEvent,
    Household,
    ReconciliationException,
    Statement,
    Transaction,
)
from spendlens_api.ledger.reconcile import (
    reconcile_account,
    reconcile_household,
    resolve_exception,
    statement_states,
)

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

SUMMARY = {"opening_balance": 0, "purchases": 1000, "closing_balance": 1000}


class Books:
    """One card account with a January statement and its one purchase."""

    household: Household
    account: Account
    statement: Statement
    purchase: Transaction

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def setup(self, **summary: Any) -> None:
        self.household = await make_household(self.session)
        self.account = await make_account(self.session, self.household)
        self.statement = await make_statement(
            self.session, self.account, summary=SUMMARY | summary
        )
        self.purchase = await make_transaction(
            self.session, self.account, statement_id=self.statement.id
        )

    async def run(self):
        return await reconcile_account(self.session, self.household.id, self.account.id)

    async def exceptions(self) -> list[ReconciliationException]:
        found = await self.session.scalars(
            select(ReconciliationException).order_by(ReconciliationException.id)
        )
        return list(found)

    async def reasons(self) -> list[tuple[str, int, str | None]]:
        found = await self.session.scalars(select(AuditEvent).order_by(AuditEvent.id))
        return [(e.entity_type, e.entity_id, (e.after or {})["status"]) for e in found]


@pytest.fixture
def books(session: AsyncSession) -> Books:
    return Books(session)


async def test_reconcile_broken_fixture_raises_exception(
    migrated: PostgresSchema, session: AsyncSession, tmp_path: Path
):
    ledger = Ledger(migrated, session, tmp_path)
    await ledger.setup()
    broken = [
        [line.replace("COFFEE HOUSE 12.34", "COFFEE HOUSE 12.35") for line in page]
        for page in pages("card")
    ]
    assert broken != pages("card")
    await ledger.load(build_pdf(broken), "card.pdf")

    (state,) = await reconcile_household(session, ledger.household.id)

    assert (state.state, state.open_exceptions) == ("exception", 1)
    assert (state.opening_balance, state.closing_balance) == (100000, 32990)
    (found,) = await session.scalars(select(ReconciliationException))
    assert (found.term, found.expected_minor, found.actual_minor) == (
        "purchases",
        25412,
        25413,
    )
    assert (found.status, found.currency) == ("open", "USD")


async def test_reconcile_twice_creates_one_exception(books: Books):
    await books.setup(purchases=1001, closing_balance=1001)

    await books.run()
    await books.run()

    (found,) = await books.exceptions()
    assert found.status == "open"
    assert await books.reasons() == [("reconciliation_exception", found.id, "open")]


async def test_reconcile_clears_exception_when_figures_agree(books: Books):
    await books.setup(purchases=1001, closing_balance=1001)
    await books.run()
    books.purchase.amount_minor = -1001

    (state,) = await books.run()

    (found,) = await books.exceptions()
    assert (found.status, found.resolution_note) == ("cleared", "figures now agree")
    assert state.state == "reconciled"
    assert [status for *_, status in await books.reasons()] == ["open", "cleared"]


async def test_resolved_exception_survives_rerun_when_unchanged(books: Books):
    await books.setup(purchases=1001, closing_balance=1001)
    await books.run()
    (found,) = await books.exceptions()
    await resolve_exception(books.session, books.household.id, found.id, "bank error")

    (state,) = await books.run()

    (found,) = await books.exceptions()
    assert (found.status, found.resolution_note) == ("resolved", "bank error")
    assert (state.state, state.open_exceptions) == ("resolved", 0)
    assert [status for *_, status in await books.reasons()] == ["open", "resolved"]


async def test_resolved_exception_reopens_as_new_row_when_figures_change(
    books: Books,
):
    await books.setup(purchases=1001, closing_balance=1001)
    await books.run()
    (found,) = await books.exceptions()
    await resolve_exception(books.session, books.household.id, found.id, "bank error")
    books.purchase.amount_minor = -999

    (state,) = await books.run()

    old, new = await books.exceptions()
    assert (old.status, old.actual_minor) == ("resolved", 1000)
    assert (new.status, new.actual_minor) == ("open", 999)
    assert state.state == "exception"


@pytest.mark.parametrize("note", ["", "  "])
async def test_resolve_exception_requires_note(books: Books, note: str):
    await books.setup(purchases=1001, closing_balance=1001)
    await books.run()
    (found,) = await books.exceptions()

    with pytest.raises(ValueError):
        await resolve_exception(books.session, books.household.id, found.id, note)

    (found,) = await books.exceptions()
    assert found.status == "open"


async def test_rows_outside_every_statement_are_unassigned(books: Books):
    await books.setup()
    outside = await make_transaction(
        books.session,
        books.account,
        txn_date=None,
        posting_date=date(2026, 3, 1),
    )
    undated = await make_transaction(books.session, books.account)

    await books.run()

    assert (outside.status, outside.statement_id) == ("unassigned", None)
    assert (undated.status, undated.statement_id) == ("posted", None)


async def test_unassigned_rows_join_statement_when_it_arrives(books: Books):
    await books.setup()
    later = await make_transaction(
        books.session,
        books.account,
        txn_date=None,
        posting_date=date(2026, 2, 3),
        status="unassigned",
    )
    await books.run()
    statement = await make_statement(
        books.session,
        books.account,
        period_start=date(2026, 2, 1),
        period_end=date(2026, 2, 28),
        summary=SUMMARY | {"opening_balance": 1000, "closing_balance": 2000},
    )

    states = await books.run()

    assert (later.status, later.statement_id) == ("posted", statement.id)
    assert [state.state for state in states] == ["reconciled", "reconciled"]


async def test_reconcile_never_touches_other_household(books: Books):
    await books.setup()
    other = Books(books.session)
    await other.setup(purchases=1001, closing_balance=1001)
    loose = await make_transaction(
        books.session, other.account, txn_date=None, posting_date=date(2026, 3, 1)
    )

    states = await reconcile_household(books.session, books.household.id)

    assert [state.statement_id for state in states] == [books.statement.id]
    assert await books.exceptions() == []
    assert loose.status == "posted"
    with pytest.raises(AppException):
        await reconcile_account(books.session, books.household.id, other.account.id)
    await other.run()
    (found,) = await books.exceptions()
    with pytest.raises(AppException):
        await resolve_exception(books.session, books.household.id, found.id, "no")
    assert found.status == "open"


async def test_reconcile_opening_balance_must_chain_from_previous_statement(
    books: Books,
):
    await books.setup()
    statement = await make_statement(
        books.session,
        books.account,
        period_start=date(2026, 2, 1),
        period_end=date(2026, 2, 28),
        summary={"opening_balance": 999, "closing_balance": 999},
    )

    await books.run()

    (found,) = await books.exceptions()
    assert (found.statement_id, found.term) == (statement.id, "opening_balance")
    assert (found.expected_minor, found.actual_minor) == (999, 1000)


async def test_statement_states_reports_without_writing(books: Books):
    await books.setup(purchases=1001, closing_balance=1001)

    (state,) = await statement_states(books.session, books.household.id)

    assert (state.state, state.open_exceptions) == ("exception", 0)
    assert await books.exceptions() == []


async def test_reconcile_queries_do_not_grow_with_rows(
    books: Books, migrated: PostgresSchema
):
    async def queries(rows: int) -> int:
        await books.setup(purchases=1)
        for _ in range(rows):
            await make_transaction(
                books.session,
                books.account,
                txn_date=None,
                posting_date=date(2026, 1, 9),
            )
        seen: list[str] = []

        def note(*args: Any) -> None:
            seen.append(args[2])

        engine = migrated.engine.sync_engine
        event.listen(engine, "before_cursor_execute", note)
        try:
            await books.run()
        finally:
            event.remove(engine, "before_cursor_execute", note)
        return len(seen)

    assert await queries(2) == await queries(20)
