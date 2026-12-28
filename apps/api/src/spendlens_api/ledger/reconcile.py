"""Comparing each statement's summary with the rows imported for it.

A difference of even one minor unit is an exception, which stays until the
figures agree or someone resolves it with a note. Statement summary figures are
non-negative magnitudes as printed; row amounts are signed from the account's
point of view.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from rn_forge.commons.exceptions import AppException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    ReconciliationException,
    Statement,
    Transaction,
)
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ingest.base import StatementSummary
from spendlens_api.ledger.audit import record_event

__all__ = [
    "Difference",
    "ExceptionNotFound",
    "ExceptionNotOpen",
    "Row",
    "State",
    "StatementState",
    "UnknownAccount",
    "awaiting_rows",
    "card_differences",
    "checking_differences",
    "open_exceptions",
    "reconcile_account",
    "reconcile_household",
    "resolve_exception",
    "statement_states",
    "unassigned_count",
]

State = Literal["reconciled", "exception", "resolved", "awaiting_rows"]

_ENTITY = "reconciliation_exception"
_BALANCES = ("opening_balance", "closing_balance")
# Stored summary values that are not terms of a check.
_EXTRAS = ("overdrafts", "finance_charges", "purchases_include_cash")
# Terms that add to what a card owes, and those that take from it.
_CARD_CHARGES = (
    "purchases",
    "fees",
    "interest",
    "cash_advances",
    "balance_transfers",
)
_CARD_CREDITS = ("payments_credits", "payments", "credits")


class UnknownAccount(AppException):
    """The household has no account with the id."""


class ExceptionNotFound(AppException):
    """The household has no reconciliation exception with the id."""


class ExceptionNotOpen(AppException):
    """Only an open reconciliation exception can be resolved."""


@dataclass(frozen=True)
class Row:
    """What the checks need of one transaction.

    A row with a `statement_id` is taken to be of the statement being checked;
    one without is placed by its posting date.
    """

    amount_minor: int
    transaction_type: str
    posting_date: date | None = None
    statement_id: int | None = None
    status: str = "posted"


@dataclass(frozen=True)
class Difference:
    """A check that failed: the statement's figure and the one it should equal."""

    term: str
    expected: int
    actual: int


@dataclass(frozen=True)
class StatementState:
    """Where one statement stands."""

    statement_id: int
    account_id: int
    period_start: date
    period_end: date
    state: State
    open_exceptions: int
    opening_balance: int | None
    closing_balance: int | None


def _counted(summary: StatementSummary, rows: Sequence[Row]) -> list[Row]:
    return [
        row
        for row in rows
        if row.status != "review"
        and (
            row.statement_id is not None
            or (
                row.posting_date is not None
                and summary.period_start <= row.posting_date <= summary.period_end
            )
        )
    ]


def awaiting_rows(summary: StatementSummary, rows: Sequence[Row]) -> bool:
    """Whether the statement shows activity and none of its rows is here yet."""
    return not _counted(summary, rows) and any(
        value for name, value in summary.fields.items() if name not in _BALANCES
    )


def _total(
    rows: Sequence[Row], *types: str, keep: Callable[[int], bool] | None = None
) -> int:
    return sum(
        row.amount_minor
        for row in rows
        if (not types or row.transaction_type in types)
        and (keep is None or keep(row.amount_minor))
    )


def _positive(amount: int) -> bool:
    return amount > 0


def _negative(amount: int) -> bool:
    return amount < 0


def _card_sums(summary: StatementSummary, rows: Sequence[Row]) -> dict[str, int]:
    """Each term the statement can be checked on, summed from its rows."""
    adjusted_up = _total(rows, "adjustment", keep=_positive)
    sums = {
        "purchases": -_total(rows, "purchase"),
        "fees": -_total(rows, "fee") - _total(rows, "adjustment", keep=_negative),
        "interest": -_total(rows, "interest"),
        "cash_advances": -_total(rows, "cash_advance"),
        "balance_transfers": -_total(rows, "transfer", keep=_negative),
    }
    if summary.extra.get("purchases_include_cash"):
        sums["purchases"] += sums.pop("cash_advances")
        # The same layout counts a fee as a purchase and prints no fees line.
        if "fees" not in summary.fields:
            sums["purchases"] += sums.pop("fees")
    if "payments_credits" in summary.fields:
        sums["payments_credits"] = _total(rows, "refund", "card_payment") + adjusted_up
    else:
        sums["payments"] = _total(rows, "card_payment")
        sums["credits"] = _total(rows, "refund") + adjusted_up
    return sums


def _differences(
    checks: Sequence[tuple[str, int, int]],
) -> list[Difference]:
    return [
        Difference(term, expected, actual)
        for term, expected, actual in checks
        if expected != actual
    ]


def card_differences(
    summary: StatementSummary, rows: Sequence[Row]
) -> list[Difference]:
    """The card checks that fail, none while the statement is awaiting rows.

    The `equation` term checks the summary against itself; each other term
    checks one summary figure against the sum of its rows. A term the summary
    does not give counts as zero.
    """
    if awaiting_rows(summary, rows):
        return []
    fields = summary.fields
    computed = (
        fields.get("opening_balance", 0)
        + sum(fields.get(term, 0) for term in _CARD_CHARGES)
        - sum(fields.get(term, 0) for term in _CARD_CREDITS)
    )
    return _differences(
        [
            ("equation", fields.get("closing_balance", 0), computed),
            *(
                (term, fields.get(term, 0), actual)
                for term, actual in _card_sums(summary, _counted(summary, rows)).items()
            ),
        ]
    )


def checking_differences(
    summary: StatementSummary, rows: Sequence[Row]
) -> list[Difference]:
    """The checking checks that fail, none while the statement is awaiting rows.

    Every row is a deposit or a withdrawal by its sign, whatever its type.
    `balance_movement` checks the opening balance and the rows against the
    closing balance.
    """
    if awaiting_rows(summary, rows):
        return []
    counted = _counted(summary, rows)
    opening, deposits, withdrawals, closing = (
        summary.fields.get(name, 0)
        for name in (
            "opening_balance",
            "deposits",
            "withdrawals",
            "closing_balance",
        )
    )
    return _differences(
        [
            ("equation", closing, opening + deposits - withdrawals),
            ("deposits", deposits, _total(counted, keep=_positive)),
            ("withdrawals", withdrawals, -_total(counted, keep=_negative)),
            ("balance_movement", closing, opening + _total(counted)),
        ]
    )


@dataclass
class _Books:
    """Everything a run reads, in a fixed number of queries."""

    accounts: Sequence[Account]
    statements: Sequence[Statement]
    transactions: Sequence[Transaction]
    exceptions: list[ReconciliationException]


async def _load(
    session: AsyncSession, household_id: int, account_id: int | None
) -> _Books:
    repository = HouseholdRepository(session, household_id)
    if account_id is None:
        accounts = await repository.list(Account)
    elif account := await repository.get(Account, account_id):
        accounts = [account]
    else:
        raise UnknownAccount("no account has id {}", account_id)
    ids = [account.id for account in accounts]
    statements = (
        await session.scalars(
            select(Statement)
            .where(
                Statement.household_id == household_id,
                Statement.account_id.in_(ids),
            )
            .order_by(
                Statement.account_id, Statement.period_start, Statement.period_end
            )
        )
    ).all()
    transactions = (
        await session.scalars(
            select(Transaction)
            .where(
                Transaction.household_id == household_id,
                Transaction.account_id.in_(ids),
            )
            .order_by(Transaction.id)
        )
    ).all()
    exceptions = (
        await session.scalars(
            select(ReconciliationException)
            .where(
                ReconciliationException.household_id == household_id,
                ReconciliationException.statement_id.in_([s.id for s in statements]),
            )
            .order_by(ReconciliationException.id)
        )
    ).all()
    return _Books(accounts, statements, transactions, list(exceptions))


def _placements(books: _Books) -> dict[int, int | None]:
    """The statement of each transaction id: its own, else by posting date."""
    periods: defaultdict[int, list[Statement]] = defaultdict(list)
    # As at import, the latest period start that holds the date wins.
    for statement in reversed(books.statements):
        periods[statement.account_id].append(statement)

    def holding(txn: Transaction) -> int | None:
        day = txn.posting_date
        if day is None:
            return None
        return next(
            (
                statement.id
                for statement in periods[txn.account_id]
                if statement.period_start <= day <= statement.period_end
            ),
            None,
        )

    return {
        txn.id: txn.statement_id if txn.statement_id is not None else holding(txn)
        for txn in books.transactions
    }


def _assign(books: _Books, placements: dict[int, int | None]) -> None:
    """Store each row's placement and mark the dated rows no statement holds."""
    for txn in books.transactions:
        found = placements[txn.id]
        if found is not None:
            txn.statement_id = found
            if txn.status == "unassigned":
                txn.status = "posted"
        elif txn.posting_date is not None and txn.status == "posted":
            txn.status = "unassigned"


def _summary(statement: Statement, last4: str) -> StatementSummary:
    # The import stores the summary's fields and extras in one object.
    stored: dict[str, Any] = statement.summary
    return StatementSummary(
        last4,
        statement.period_start,
        statement.period_end,
        {
            name: value
            for name, value in stored.items()
            if isinstance(value, int) and name not in _EXTRAS
        },
        stored,
    )


def _check(
    books: _Books, placements: dict[int, int | None]
) -> list[tuple[Statement, bool, list[Difference]]]:
    """Each statement with whether it awaits rows and what differs."""
    rows: defaultdict[int, list[Row]] = defaultdict(list)
    for txn in books.transactions:
        found = placements[txn.id]
        if found is not None:
            rows[found].append(
                Row(
                    txn.amount_minor,
                    txn.transaction_type,
                    txn.posting_date,
                    found,
                    txn.status,
                )
            )
    accounts = {account.id: account for account in books.accounts}
    closings = {
        (s.account_id, s.period_end): s.summary.get("closing_balance")
        for s in books.statements
    }
    results: list[tuple[Statement, bool, list[Difference]]] = []
    for statement in books.statements:
        account = accounts[statement.account_id]
        summary = _summary(statement, account.last4)
        if awaiting_rows(summary, rows[statement.id]):
            results.append((statement, True, []))
            continue
        check = (
            card_differences
            if account.account_type == "credit_card"
            else checking_differences
        )
        differences = check(summary, rows[statement.id])
        previous = closings.get(
            (statement.account_id, statement.period_start - timedelta(days=1))
        )
        opening = summary.fields.get("opening_balance")
        if previous is not None and opening is not None and opening != previous:
            differences.append(Difference("opening_balance", opening, previous))
        results.append((statement, False, differences))
    return results


def _same_figures(row: ReconciliationException, difference: Difference) -> bool:
    return (row.expected_minor, row.actual_minor) == (
        difference.expected,
        difference.actual,
    )


def _figures(row: ReconciliationException) -> dict[str, Any]:
    return {
        "status": row.status,
        "term": row.term,
        "expected_minor": row.expected_minor,
        "actual_minor": row.actual_minor,
    }


async def _record(
    session: AsyncSession,
    household_id: int,
    books: _Books,
    results: Sequence[tuple[Statement, bool, list[Difference]]],
) -> None:
    """Open, update and clear exceptions so they match what differs now."""
    repository = HouseholdRepository(session, household_id)
    currencies = {account.id: account.currency for account in books.accounts}
    latest = {(row.statement_id, row.term): row for row in books.exceptions}
    # Each touched exception with what it held before and why it changed.
    changed: list[
        tuple[ReconciliationException, dict[str, Any] | None, str | None]
    ] = []
    for statement, awaiting, differences in results:
        if awaiting:
            continue
        for difference in differences:
            row = latest.pop((statement.id, difference.term), None)
            if row is not None and row.status == "open":
                if not _same_figures(row, difference):
                    before = _figures(row)
                    row.expected_minor = difference.expected
                    row.actual_minor = difference.actual
                    changed.append((row, before, "figures changed"))
                continue
            if (
                row is not None
                and row.status == "resolved"
                and _same_figures(row, difference)
            ):
                continue
            row = ReconciliationException(
                household_id=household_id,
                statement_id=statement.id,
                term=difference.term,
                expected_minor=difference.expected,
                actual_minor=difference.actual,
                currency=currencies[statement.account_id],
                status="open",
            )
            repository.add(row)
            books.exceptions.append(row)
            changed.append((row, None, None))
    checked = {statement.id for statement, awaiting, _ in results if not awaiting}
    # What is left in `latest` no longer differs.
    for (statement_id, _), row in latest.items():
        if statement_id in checked and row.status == "open":
            before = _figures(row)
            row.status = "cleared"
            row.resolution_note = "figures now agree"
            changed.append((row, before, row.resolution_note))
    await session.flush()
    for row, before, reason in changed:
        record_event(
            session,
            household_id,
            actor="reconcile",
            entity_type=_ENTITY,
            entity_id=row.id,
            before=before,
            after=_figures(row),
            reason=reason,
        )
    await session.flush()


def _states(
    books: _Books, results: Sequence[tuple[Statement, bool, list[Difference]]]
) -> list[StatementState]:
    stored: defaultdict[int, list[ReconciliationException]] = defaultdict(list)
    for row in books.exceptions:
        stored[row.statement_id].append(row)
    states: list[StatementState] = []
    for statement, awaiting, differences in results:
        rows = stored[statement.id]
        still_open = sum(row.status == "open" for row in rows)
        resolved = [row for row in rows if row.status == "resolved"]
        state: State
        if awaiting:
            state = "awaiting_rows"
        elif still_open or any(
            not any(
                row.term == difference.term and _same_figures(row, difference)
                for row in resolved
            )
            for difference in differences
        ):
            state = "exception"
        else:
            state = "resolved" if resolved else "reconciled"
        states.append(
            StatementState(
                statement.id,
                statement.account_id,
                statement.period_start,
                statement.period_end,
                state,
                still_open,
                statement.summary.get("opening_balance"),
                statement.summary.get("closing_balance"),
            )
        )
    return states


async def _reconcile(
    session: AsyncSession, household_id: int, account_id: int | None
) -> list[StatementState]:
    books = await _load(session, household_id, account_id)
    placements = _placements(books)
    _assign(books, placements)
    results = _check(books, placements)
    await _record(session, household_id, books, results)
    return _states(books, results)


async def reconcile_account(
    session: AsyncSession, household_id: int, account_id: int
) -> list[StatementState]:
    """Reconcile one account's statements, in period order.

    Places rows in statements by posting date, marks those no statement holds
    `unassigned`, and opens or clears exceptions, each with an audit event.

    Raises:
        UnknownAccount: the household has no such account.
    """
    return await _reconcile(session, household_id, account_id)


async def reconcile_household(
    session: AsyncSession, household_id: int
) -> list[StatementState]:
    """Reconcile every account of the household, as `reconcile_account` does."""
    return await _reconcile(session, household_id, None)


async def statement_states(
    session: AsyncSession, household_id: int
) -> list[StatementState]:
    """Return where every statement of the household stands, writing nothing.

    A difference no run has recorded yet makes its statement an `exception`
    although it has no open exception.
    """
    books = await _load(session, household_id, None)
    return _states(books, _check(books, _placements(books)))


async def resolve_exception(
    session: AsyncSession, household_id: int, exception_id: int, note: str
) -> None:
    """Accept an open exception's difference, saying why. Amounts stay as they are.

    Raises:
        ValueError: the note is empty or blank.
        ExceptionNotFound: the household has no such exception.
        ExceptionNotOpen: it is already resolved or cleared.
    """
    note = note.strip()
    if not note:
        raise ValueError("resolving an exception needs a note")
    repository = HouseholdRepository(session, household_id)
    row = await repository.get(ReconciliationException, exception_id)
    if row is None:
        raise ExceptionNotFound("no exception has id {}", exception_id)
    if row.status != "open":
        raise ExceptionNotOpen("exception {} is {}", exception_id, row.status)
    before = _figures(row)
    row.status = "resolved"
    row.resolution_note = note
    record_event(
        session,
        household_id,
        actor="user",
        entity_type=_ENTITY,
        entity_id=row.id,
        before=before,
        after=_figures(row),
        reason=note,
    )
    await session.flush()


async def open_exceptions(
    session: AsyncSession, household_id: int
) -> Sequence[ReconciliationException]:
    """Return the household's open exceptions, oldest first."""
    found = await session.scalars(
        select(ReconciliationException)
        .where(
            ReconciliationException.household_id == household_id,
            ReconciliationException.status == "open",
        )
        .order_by(ReconciliationException.id)
    )
    return found.all()


async def unassigned_count(
    session: AsyncSession, household_id: int, account_ids: Sequence[int]
) -> int:
    """Count the rows of the accounts that no statement holds."""
    found = await session.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(
            Transaction.household_id == household_id,
            Transaction.account_id.in_(account_ids),
            Transaction.status == "unassigned",
        )
    )
    return found or 0
