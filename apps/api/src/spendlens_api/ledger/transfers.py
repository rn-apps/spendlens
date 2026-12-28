"""Pairing card payments and transfers, which are not spend.

A card payment is a checking debit and the card credit it paid; a transfer is a
debit of one checking account and the matching credit of another. Savings
accounts count as checking. Two rows are candidates when they are on different
accounts, their amounts are exact opposites in one currency and their ledger
dates are at most five days apart. A pair is linked only when neither row has
another candidate.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import Account, Statement, Transaction, TransferLink
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.audit import record_event
from spendlens_api.ledger.review import ReviewItem, TransferReview

__all__ = [
    "Movement",
    "Pair",
    "RowDetail",
    "match_card_payments",
    "match_transfers",
    "row_details",
    "run_matching",
    "transfer_review_items",
]

_WINDOW = timedelta(days=5)
_CHECKING = ("checking", "savings")


@dataclass(frozen=True)
class Movement:
    """What matching needs of one transaction. Money out is negative."""

    transaction_id: int
    account_id: int
    amount_minor: int
    currency: str
    ledger_date: date


@dataclass(frozen=True)
class Pair:
    """The transaction that paid out and the one that received."""

    outflow_id: int
    inflow_id: int


@dataclass(frozen=True)
class RowDetail:
    """What a listing shows of one transaction."""

    ledger_date: date
    amount_minor: int
    currency: str
    last4: str


@dataclass
class _Pools:
    """The unlinked rows that may take part, by what they can be."""

    card_debits: list[Movement] = field(default_factory=list[Movement])
    card_credits: list[Movement] = field(default_factory=list[Movement])
    transfer_debits: list[Movement] = field(default_factory=list[Movement])
    transfer_credits: list[Movement] = field(default_factory=list[Movement])


def _day(movement: Movement) -> date:
    return movement.ledger_date


def _candidates(debits: Sequence[Movement], credits: Sequence[Movement]) -> list[Pair]:
    by_amount: defaultdict[tuple[str, int], list[Movement]] = defaultdict(list)
    for credit in sorted(credits, key=_day):
        by_amount[credit.currency, credit.amount_minor].append(credit)
    found: list[Pair] = []
    for debit in debits:
        same = by_amount.get((debit.currency, -debit.amount_minor), [])
        start = bisect_left(same, debit.ledger_date - _WINDOW, key=_day)
        end = bisect_right(same, debit.ledger_date + _WINDOW, key=_day)
        found.extend(
            Pair(debit.transaction_id, credit.transaction_id)
            for credit in same[start:end]
            if credit.account_id != debit.account_id
        )
    return found


def _mutually_unique(candidates: Sequence[Pair]) -> list[Pair]:
    outflows = Counter(pair.outflow_id for pair in candidates)
    inflows = Counter(pair.inflow_id for pair in candidates)
    return [
        pair
        for pair in candidates
        if outflows[pair.outflow_id] == 1 and inflows[pair.inflow_id] == 1
    ]


def match_card_payments(
    debits: Sequence[Movement], credits: Sequence[Movement]
) -> list[Pair]:
    """Pair checking debits with the card credits they unambiguously paid."""
    return _mutually_unique(_candidates(debits, credits))


def match_transfers(
    debits: Sequence[Movement], credits: Sequence[Movement]
) -> list[Pair]:
    """Pair debits and credits of checking accounts that match unambiguously."""
    return _mutually_unique(_candidates(debits, credits))


async def _pools(session: AsyncSession, household_id: int) -> _Pools:
    linked = exists().where(
        TransferLink.household_id == household_id,
        or_(
            TransferLink.outflow_txn_id == Transaction.id,
            TransferLink.inflow_txn_id == Transaction.id,
        ),
    )
    rows = await session.execute(
        select(Transaction, Account.account_type)
        .join(Account, Account.id == Transaction.account_id)
        .where(
            Transaction.household_id == household_id,
            Account.household_id == household_id,
            Transaction.status != "review",
            ~linked,
            or_(
                and_(
                    Account.account_type == "credit_card",
                    Transaction.amount_minor > 0,
                    Transaction.transaction_type == "card_payment",
                ),
                and_(
                    Account.account_type.in_(_CHECKING),
                    Transaction.amount_minor != 0,
                    Transaction.transaction_type.in_(
                        ("other", "card_payment", "transfer")
                    ),
                ),
            ),
        )
        .order_by(Transaction.ledger_date, Transaction.id)
    )
    pools = _Pools()
    for txn, account_type in rows.tuples():
        # A type set by hand keeps the row out of the pairings that change it.
        by_hand = txn.details.get("type_source") == "manual"
        movement = Movement(
            txn.id, txn.account_id, txn.amount_minor, txn.currency, txn.ledger_date
        )
        if account_type == "credit_card":
            pools.card_credits.append(movement)
        elif txn.amount_minor > 0:
            if not by_hand or txn.transaction_type == "transfer":
                pools.transfer_credits.append(movement)
        else:
            if txn.transaction_type != "transfer" and (
                not by_hand or txn.transaction_type == "card_payment"
            ):
                pools.card_debits.append(movement)
            if txn.transaction_type != "card_payment" and (
                not by_hand or txn.transaction_type == "transfer"
            ):
                pools.transfer_debits.append(movement)
    return pools


async def run_matching(session: AsyncSession, household_id: int) -> list[Pair]:
    """Link every unambiguous card payment and transfer not yet linked.

    A row whose type was set by hand is paired only as that type.

    Both rows of a new link take the type `card_payment` or `transfer`, and
    each link gets an audit event. A debit with candidates of both kinds is
    ambiguous and stays unlinked.

    Returns:
        The pairs linked by this run.
    """
    pools = await _pools(session, household_id)
    card_payments = match_card_payments(pools.card_debits, pools.card_credits)
    transfers = match_transfers(pools.transfer_debits, pools.transfer_credits)
    both_kinds = {
        pair.outflow_id for pair in _candidates(pools.card_debits, pools.card_credits)
    } & {
        pair.outflow_id
        for pair in _candidates(pools.transfer_debits, pools.transfer_credits)
    }
    kinds: tuple[tuple[Literal["card_payment", "transfer"], list[Pair]], ...] = (
        ("card_payment", card_payments),
        ("transfer", transfers),
    )
    planned = [
        (kind, pair)
        for kind, pairs in kinds
        for pair in pairs
        if pair.outflow_id not in both_kinds
    ]
    repository = HouseholdRepository(session, household_id)
    ids = [i for _, pair in planned for i in (pair.outflow_id, pair.inflow_id)]
    rows = {
        txn.id: txn
        for txn in await session.scalars(
            select(Transaction).where(
                Transaction.household_id == household_id, Transaction.id.in_(ids)
            )
        )
    }
    links: list[tuple[TransferLink, str, dict[str, str]]] = []
    for kind, pair in planned:
        outflow, inflow = rows[pair.outflow_id], rows[pair.inflow_id]
        before = {
            "outflow_type": outflow.transaction_type,
            "inflow_type": inflow.transaction_type,
        }
        outflow.transaction_type = inflow.transaction_type = kind
        link = TransferLink(
            household_id=household_id,
            outflow_txn_id=outflow.id,
            inflow_txn_id=inflow.id,
            match_method="auto",
            confidence=Decimal(1),
        )
        repository.add(link)
        links.append((link, kind, before))
    await session.flush()
    for link, kind, before in links:
        record_event(
            session,
            household_id,
            actor="match",
            entity_type="transfer_link",
            entity_id=link.id,
            before=before,
            after={
                "outflow_txn_id": link.outflow_txn_id,
                "inflow_txn_id": link.inflow_txn_id,
                "match_method": link.match_method,
                "outflow_type": kind,
                "inflow_type": kind,
            },
            reason=None,
        )
    await session.flush()
    return [pair for _, pair in planned]


def _groups(candidates: Iterable[Pair]) -> list[set[int]]:
    """The sets of transactions that candidate pairs connect."""
    neighbours: defaultdict[int, set[int]] = defaultdict(set)
    for pair in candidates:
        neighbours[pair.outflow_id].add(pair.inflow_id)
        neighbours[pair.inflow_id].add(pair.outflow_id)
    groups: list[set[int]] = []
    seen: set[int] = set()
    for start in neighbours:
        if start in seen:
            continue
        group, pending = {start}, [start]
        while pending:
            new = neighbours[pending.pop()] - group
            group |= new
            pending.extend(new)
        seen |= group
        groups.append(group)
    return groups


async def _covered(session: AsyncSession, household_id: int) -> list[tuple[date, date]]:
    """The date ranges the household's checking accounts have records for."""
    checking = select(Account.id).where(
        Account.household_id == household_id, Account.account_type.in_(_CHECKING)
    )
    statements = await session.execute(
        select(Statement.period_start, Statement.period_end).where(
            Statement.household_id == household_id,
            Statement.account_id.in_(checking),
        )
    )
    # Each account's rows cover the span from its first to its last.
    spans = await session.execute(
        select(func.min(Transaction.ledger_date), func.max(Transaction.ledger_date))
        .where(
            Transaction.household_id == household_id,
            Transaction.account_id.in_(checking),
            Transaction.status != "review",
        )
        .group_by(Transaction.account_id)
    )
    return [*statements.tuples(), *spans.tuples()]


async def transfer_review_items(
    session: AsyncSession, household_id: int
) -> TransferReview:
    """List what matching cannot pair among the unlinked rows, writing nothing.

    Rows connected by more than one possible pairing make one
    `ambiguous_transfer` item. A card payment with no candidate debit makes an
    `unmatched_card_payment` item if a checking account has a statement or rows
    covering its date, and is otherwise only counted. Call it after
    `run_matching`: an unambiguous pair not yet linked is not listed.
    """
    pools = await _pools(session, household_id)
    candidates = [
        *_candidates(pools.card_debits, pools.card_credits),
        *_candidates(pools.transfer_debits, pools.transfer_credits),
    ]
    movements = {
        movement.transaction_id: movement
        for pool in (
            pools.card_debits,
            pools.card_credits,
            pools.transfer_debits,
            pools.transfer_credits,
        )
        for movement in pool
    }

    def order(transaction_id: int) -> tuple[date, int]:
        return movements[transaction_id].ledger_date, transaction_id

    items = [
        ReviewItem(
            "ambiguous_transfer",
            tuple(sorted(group, key=order)),
            "more than one possible pairing",
        )
        for group in _groups(candidates)
        if len(group) > 2
    ]
    paired = {pair.inflow_id for pair in candidates}
    covered = await _covered(session, household_id)
    uncovered = 0
    for credit in pools.card_credits:
        if credit.transaction_id in paired:
            continue
        if any(first <= credit.ledger_date <= last for first, last in covered):
            items.append(
                ReviewItem(
                    "unmatched_card_payment",
                    (credit.transaction_id,),
                    "no checking debit matches this card payment",
                )
            )
        else:
            uncovered += 1
    items.sort(key=lambda item: (item.kind, order(item.transaction_ids[0])))
    return TransferReview(tuple(items), uncovered)


async def row_details(
    session: AsyncSession, household_id: int, transaction_ids: Iterable[int]
) -> dict[int, RowDetail]:
    """Return what a listing shows of each of the household's transactions."""
    rows = await session.execute(
        select(
            Transaction.id,
            Transaction.ledger_date,
            Transaction.amount_minor,
            Transaction.currency,
            Account.last4,
        )
        .join(Account, Account.id == Transaction.account_id)
        .where(
            Transaction.household_id == household_id,
            Account.household_id == household_id,
            Transaction.id.in_(list(transaction_ids)),
        )
    )
    return {
        transaction_id: RowDetail(day, amount, currency, last4)
        for transaction_id, day, amount, currency, last4 in rows.tuples()
    }
