"""File and row deduplication, and matching a transaction across formats.

A file is known by the hash of its bytes. Within one format a row is known by
its fingerprint. A row with a new fingerprint may be another format's printing
of a transaction the ledger already holds. Whatever cannot be told apart is
inserted for review; nothing is merged on a guess and nothing is deleted.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal, cast

from sqlalchemy import BigInteger, String, any_, exists, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    ImportJob,
    RawTransaction,
    SourceFile,
    Transaction,
)
from spendlens_api.ingest.normalize import NormalizedRow
from spendlens_api.ingest.storage import FileStore
from spendlens_api.money import to_minor

__all__ = [
    "InsertCounts",
    "RegisterOutcome",
    "assign_ordinals",
    "fingerprint",
    "insert_transactions",
    "register_source_file",
]

RegisterOutcome = Literal["new", "already_imported", "restored"]

# The rows of one file that only their ordinal tells apart.
_Group = tuple[date, int, str]


@dataclass(frozen=True)
class InsertCounts:
    """What became of the rows of one file.

    `rows_new` counts every new transaction; `rows_review` counts those of them
    that are in review.
    """

    rows_new: int
    rows_matched: int
    rows_duplicate: int
    rows_review: int


async def register_source_file(
    session: AsyncSession,
    store: FileStore,
    household_id: int,
    data: bytes,
    filename: str,
    media_type: str,
    uploaded_by: str | None,
) -> tuple[SourceFile, RegisterOutcome]:
    """Record a file of the household and store its bytes, once per content.

    `already_imported` means the household has these bytes and nothing was
    written; `restored` means they had been deleted and are stored again.
    """
    source = await session.scalar(
        select(SourceFile).where(
            SourceFile.household_id == household_id,
            SourceFile.sha256 == hashlib.sha256(data).hexdigest(),
        )
    )
    if source is not None and source.deleted_at is None:
        return source, "already_imported"
    stored = store.put(data)
    outcome: RegisterOutcome = "restored"
    if source is None:
        outcome = "new"
        source = SourceFile(
            household_id=household_id,
            sha256=stored.sha256,
            original_filename=filename,
            media_type=media_type,
            size_bytes=stored.size_bytes,
            uploaded_by=uploaded_by,
            uploaded_at=datetime.now(UTC),
        )
        session.add(source)
    source.blob_path = str(stored.path)
    source.deleted_at = None
    await session.flush()
    return source, outcome


def _row_date(row: NormalizedRow) -> date:
    # A raw row always has one of the two.
    return cast("date", row.row.posting_date or row.row.txn_date)


def _group(row: NormalizedRow) -> _Group:
    return _row_date(row), row.amount_minor, row.match_text


def assign_ordinals(rows: Sequence[NormalizedRow]) -> list[int]:
    """Number each row, from 1, among the rows of one file that are alike.

    Rows are alike when they share a row date, amount and normalized
    description. The result is in the order of `rows`.
    """
    seen: Counter[_Group] = Counter()
    ordinals: list[int] = []
    for row in rows:
        seen[_group(row)] += 1
        ordinals.append(seen[_group(row)])
    return ordinals


def _digest(prefix: str, *fields: object) -> str:
    joined = "\x1f".join(str(value) for value in fields)
    return f"{prefix}:{hashlib.sha256(joined.encode()).hexdigest()}"


def _content_fingerprint(account_id: int, group: _Group, ordinal: int) -> str:
    row_date, amount_minor, match_text = group
    return _digest(
        "fp", account_id, row_date.isoformat(), amount_minor, match_text, ordinal
    )


def fingerprint(account_id: int, row: NormalizedRow, ordinal: int) -> str:
    """The identity of `row` within its account and source format.

    It is the issuer's transaction ID when the row has one, and otherwise the
    row's content and `ordinal`. Stored values depend on this form.
    """
    if row.row.issuer_txn_id:
        return _digest("id", account_id, row.row.issuer_txn_id)
    return _content_fingerprint(account_id, _group(row), ordinal)


async def _existing_rows(
    session: AsyncSession,
    account_id: int,
    source_format: str,
    prints: Iterable[str],
) -> dict[str, int]:
    """The source file of each of `prints` the account already has."""
    query = (
        select(RawTransaction.fingerprint, ImportJob.source_file_id)
        .join(ImportJob, ImportJob.id == RawTransaction.import_job_id)
        .where(
            RawTransaction.account_id == account_id,
            RawTransaction.source_format == source_format,
            # One array parameter, however many rows the file has.
            RawTransaction.fingerprint == any_(literal(list(prints), ARRAY(String))),
        )
    )
    return {found: source for found, source in await session.execute(query)}


async def _known_rows(
    session: AsyncSession,
    account_id: int,
    source_format: str,
    prints: Sequence[str],
    group_sizes: dict[_Group, int],
) -> dict[str, int]:
    """Existing fingerprints among `prints` and every ordinal of each group."""
    known = await _existing_rows(
        session,
        account_id,
        source_format,
        [
            *prints,
            *(
                _content_fingerprint(account_id, group, size + 1)
                for group, size in group_sizes.items()
            ),
        ],
    )
    # An earlier file may have had more alike rows than this one: look further,
    # doubling each time, in the groups whose last probed ordinal exists.
    probed = {group: size + 1 for group, size in group_sizes.items()}
    while longer := [
        group
        for group, last in probed.items()
        if _content_fingerprint(account_id, group, last) in known
    ]:
        wanted: list[str] = []
        further: dict[_Group, int] = {}
        for group in longer:
            last = probed[group]
            further[group] = last * 2
            wanted.extend(
                _content_fingerprint(account_id, group, ordinal)
                for ordinal in range(last + 1, last * 2 + 1)
            )
        known |= await _existing_rows(session, account_id, source_format, wanted)
        probed = further
    return known


def _collisions(
    account_id: int,
    source_file_id: int,
    rows: Sequence[NormalizedRow],
    groups: dict[_Group, list[int]],
    known: dict[str, int],
) -> tuple[set[int], list[dict[str, Any]]]:
    """Find the groups whose ordinals do not line up with earlier files.

    Returns the positions of the rows to hold for review and the exceptions to
    record.
    """
    dates = {_row_date(row) for row in rows}
    edges = {min(dates), max(dates)} if dates else set[date]()
    review: set[int] = set()
    exceptions: list[dict[str, Any]] = []
    for group, positions in groups.items():
        existing = 0
        ordinal = 1
        while (found := _content_fingerprint(account_id, group, ordinal)) in known:
            existing += known[found] != source_file_id
            ordinal += 1
        incoming = len(positions)
        if existing in (0, incoming):
            continue
        review.update(positions[existing:])
        # An export can cut its first and last day part way through.
        if incoming < existing and group[0] in edges:
            continue
        exceptions.append(
            {
                "kind": "ordinal_mismatch",
                "fingerprint": _content_fingerprint(account_id, group, 1),
                "existing": existing,
                "incoming": incoming,
            }
        )
    return review, exceptions


def _shared_dates(row: NormalizedRow, txn: Transaction) -> tuple[date, date] | None:
    """The row's and the transaction's date of a kind both have."""
    if row.row.txn_date and txn.txn_date:
        return row.row.txn_date, txn.txn_date
    if row.row.posting_date and txn.posting_date:
        return row.row.posting_date, txn.posting_date
    return None


def _days_apart(row: NormalizedRow, txn: Transaction) -> int | None:
    shared = _shared_dates(row, txn)
    return None if shared is None else abs((shared[0] - shared[1]).days)


def _clusters(
    edges: dict[int, list[Transaction]],
) -> Iterable[tuple[list[int], list[Transaction]]]:
    """Split rows and their candidates into the sets that are linked together."""
    rows_of: defaultdict[int, list[int]] = defaultdict(list)
    for position, candidates in edges.items():
        for txn in candidates:
            rows_of[txn.id].append(position)
    seen: set[int] = set()
    for start in edges:
        if start in seen:
            continue
        seen.add(start)
        positions = [start]
        found: dict[int, Transaction] = {}
        # `positions` grows while it is walked.
        for position in positions:
            for txn in edges[position]:
                if txn.id in found:
                    continue
                found[txn.id] = txn
                for other in rows_of[txn.id]:
                    if other not in seen:
                        seen.add(other)
                        positions.append(other)
        yield positions, list(found.values())


def _edges(
    rows: Sequence[NormalizedRow],
    positions: Iterable[int],
    candidates: dict[int, list[Transaction]],
    days: int,
) -> dict[int, list[Transaction]]:
    edges: dict[int, list[Transaction]] = {}
    for position in positions:
        row = rows[position]
        near = [
            txn
            for txn in candidates.get(row.amount_minor, [])
            if (apart := _days_apart(row, txn)) is not None and apart <= days
        ]
        if near:
            edges[position] = near
    return edges


def _match(
    rows: Sequence[NormalizedRow],
    positions: Sequence[int],
    candidates: dict[int, list[Transaction]],
) -> tuple[dict[int, Transaction], set[int], list[dict[str, Any]]]:
    """Pair rows with the transactions another format already made.

    Returns the pairs by row position, the positions to hold for review and the
    exceptions to record.
    """
    pairs: dict[int, Transaction] = {}
    review: set[int] = set()
    exceptions: list[dict[str, Any]] = []
    taken: set[int] = set()

    exact = _edges(rows, positions, candidates, days=0)
    for cluster, found in _clusters(exact):
        taken.update(txn.id for txn in found)
        cluster.sort(
            key=lambda i: (rows[i].row.txn_date or _row_date(rows[i]), i),
        )
        found.sort(key=lambda t: (t.txn_date or t.ledger_date, t.id))
        ordered = list(zip(cluster, found, strict=False))
        if len(cluster) == len(found) and all(
            _days_apart(rows[i], txn) == 0 for i, txn in ordered
        ):
            pairs.update(ordered)
            continue
        first = cluster[0]
        shared = cast("tuple[date, date]", _shared_dates(rows[first], exact[first][0]))
        review.update(cluster)
        exceptions.append(
            {
                "kind": "format_mismatch",
                "key": {
                    "amount_minor": rows[first].amount_minor,
                    "date": shared[0].isoformat(),
                },
                "existing": len(found),
                "incoming": len(cluster),
            }
        )

    free = {
        amount: [txn for txn in found if txn.id not in taken]
        for amount, found in candidates.items()
    }
    left = [position for position in positions if position not in exact]
    for cluster, found in _clusters(_edges(rows, left, free, days=1)):
        if len(cluster) == 1 and len(found) == 1:
            pairs[cluster[0]] = found[0]
    return pairs, review, exceptions


async def _candidates(
    session: AsyncSession,
    account: Account,
    source_format: str,
    amounts: Iterable[int],
) -> dict[int, list[Transaction]]:
    """The account's transactions without a row of `source_format`, by amount."""
    query = select(Transaction).where(
        Transaction.household_id == account.household_id,
        Transaction.account_id == account.id,
        Transaction.amount_minor
        == any_(literal(list(set(amounts)), ARRAY(BigInteger))),
        ~exists().where(
            RawTransaction.transaction_id == Transaction.id,
            RawTransaction.source_format == source_format,
        ),
    )
    by_amount: defaultdict[int, list[Transaction]] = defaultdict(list)
    for txn in await session.scalars(query):
        by_amount[txn.amount_minor].append(txn)
    return by_amount


def _details(row: NormalizedRow) -> dict[str, Any]:
    details: dict[str, Any] = {}
    if row.row.category_hint:
        details["category_hint"] = row.row.category_hint
    if row.row.original_amount is not None and row.row.original_currency:
        details["original"] = {
            "amount_minor": to_minor(
                row.row.original_amount, row.row.original_currency
            ),
            "currency": row.row.original_currency,
        }
    return details


def _fill(
    txn: Transaction,
    row: NormalizedRow,
    statement_id: int | None,
    statement_for: Callable[[date], int | None],
) -> None:
    """Give a matched transaction what it lacks and `row` has."""
    txn.txn_date = txn.txn_date or row.row.txn_date
    posting_date = txn.posting_date or row.row.posting_date
    txn.posting_date = posting_date
    if statement_id is not None:
        txn.statement_id = statement_id
    elif txn.statement_id is None and posting_date is not None:
        txn.statement_id = statement_for(posting_date)
    if txn.statement_id is not None and txn.status == "unassigned":
        txn.status = "posted"
    by_hand = txn.details.get("type_source") == "manual"
    if txn.transaction_type == "other" and not by_hand:
        txn.transaction_type = row.row.transaction_type
    if row.row.category_hint and "category_hint" not in txn.details:
        txn.details = {**txn.details, "category_hint": row.row.category_hint}


async def insert_transactions(
    session: AsyncSession,
    *,
    household_id: int,
    account: Account,
    import_job: ImportJob,
    rows: Sequence[NormalizedRow],
    statement_id: int | None,
    statement_for: Callable[[date], int | None],
) -> InsertCounts:
    """Write one file's rows to the ledger, each real transaction once.

    Every row that is not a duplicate gets a raw row, which either creates a
    transaction or is attached to one that another format created. Rows that
    cannot safely be told apart create transactions in review, and the reason is
    appended to the job's exceptions.

    Args:
        import_job: A flushed job of `account`; its source format and file
            decide what the rows are compared with.
        statement_id: The statement the file itself is, for a PDF.
        statement_for: The statement holding a posting date, used when
            `statement_id` is `None`.
    """
    source_format = import_job.source_format
    ordinals = assign_ordinals(rows)
    prints = [
        fingerprint(account.id, row, ordinal)
        for row, ordinal in zip(rows, ordinals, strict=True)
    ]
    groups: defaultdict[_Group, list[int]] = defaultdict(list)
    for position, row in enumerate(rows):
        if not row.row.issuer_txn_id:
            groups[_group(row)].append(position)
    known = await _known_rows(
        session,
        account.id,
        source_format,
        prints,
        {group: len(positions) for group, positions in groups.items()},
    )
    collided, exceptions = _collisions(
        account.id, import_job.source_file_id, rows, groups, known
    )

    fresh: list[int] = []
    seen = set(known)
    for position, found in enumerate(prints):
        if found not in seen:
            seen.add(found)
            fresh.append(position)

    unmatched = [position for position in fresh if position not in collided]
    candidates = await _candidates(
        session,
        account,
        source_format,
        (rows[position].amount_minor for position in unmatched),
    )
    pairs, mismatched, format_exceptions = _match(rows, unmatched, candidates)
    review = collided | mismatched

    created: dict[int, Transaction] = {}
    for position in fresh:
        if position in pairs:
            continue
        row = rows[position]
        statement = statement_id
        if statement is None and row.row.posting_date is not None:
            statement = statement_for(row.row.posting_date)
        status = "unassigned" if statement is None else "posted"
        created[position] = Transaction(
            household_id=household_id,
            account_id=account.id,
            statement_id=statement,
            txn_date=row.row.txn_date,
            posting_date=row.row.posting_date,
            amount_minor=row.amount_minor,
            currency=row.currency,
            transaction_type=row.row.transaction_type,
            merchant=row.merchant,
            description=row.description,
            status="review" if position in review else status,
            details=_details(row),
        )
    for position, txn in pairs.items():
        _fill(txn, rows[position], statement_id, statement_for)
    session.add_all(created.values())
    await session.flush()

    ledger = created | pairs
    session.add_all(
        RawTransaction(
            household_id=household_id,
            import_job_id=import_job.id,
            account_id=account.id,
            source_format=source_format,
            row_ref=rows[position].row.row_ref,
            columns=rows[position].row.columns,
            fingerprint=prints[position],
            occurrence=ordinals[position],
            transaction_id=ledger[position].id,
        )
        for position in fresh
    )
    if exceptions or format_exceptions:
        import_job.exceptions = [
            *import_job.exceptions,
            *exceptions,
            *format_exceptions,
        ]
    await session.flush()
    return InsertCounts(
        rows_new=len(created),
        rows_matched=len(pairs),
        rows_duplicate=len(rows) - len(fresh),
        rows_review=len(review & created.keys()),
    )
