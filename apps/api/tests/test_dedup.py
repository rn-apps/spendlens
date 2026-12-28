"""File and row deduplication, and matching across formats."""

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from factories import make_account, make_household, make_import_job, make_statement
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    Base,
    Household,
    ImportJob,
    RawTransaction,
    SourceFile,
    Transaction,
)
from spendlens_api.ingest.base import RawRow
from spendlens_api.ingest.dedup import (
    InsertCounts,
    assign_ordinals,
    fingerprint,
    insert_transactions,
    register_source_file,
)
from spendlens_api.ingest.normalize import NormalizedRow, normalize_rows
from spendlens_api.ingest.storage import FileStore, init_key


def postgres[F: Callable[..., object]](test: F) -> F:
    """Mark a test that runs on the database."""
    return pytest.mark.postgres(pytest.mark.asyncio(test))


def _day(day: int) -> date:
    return date(2026, 1, day)


def _row(
    day: int = 5,
    amount: str = "-12.50",
    description: str = "EXAMPLE STORE",
    **overrides: Any,
) -> NormalizedRow:
    values: dict[str, Any] = {
        "row_ref": "1",
        "columns": {"Description": description},
        "txn_date": None,
        "posting_date": _day(day),
        "amount": Decimal(amount),
        "description": description,
        "issuer_txn_id": None,
        "pending": False,
        "transaction_type": "purchase",
        "original_amount": None,
        "original_currency": None,
    }
    return normalize_rows([RawRow(**(values | overrides))], "USD")[0][0]


def _pdf_row(
    day: int = 5, amount: str = "-12.50", description: str = "EXAMPLE STORE"
) -> NormalizedRow:
    return _row(day, amount, description, txn_date=_day(day), posting_date=None)


def _card_row(
    day: int = 5, amount: str = "-12.50", description: str = "EXAMPLE STORE"
) -> NormalizedRow:
    """A CSV row that carries both dates, posted two days after the purchase."""
    return _row(
        day, amount, description, txn_date=_day(day), posting_date=_day(day + 2)
    )


# Ordinals and fingerprints


def test_fingerprint_uses_issuer_id_when_present() -> None:
    value = fingerprint(1, _row(issuer_txn_id="ABC"), 1)

    assert value.startswith("id:")
    assert len(value) == 67
    assert value == fingerprint(1, _row(9, "-1.00", "OTHER", issuer_txn_id="ABC"), 2)


def test_fingerprint_content_form_is_stable() -> None:
    value = fingerprint(1, _row(), 1)

    assert value == fingerprint(1, _row(), 1)
    assert value.startswith("fp:")
    assert len(value) == 67


def test_fingerprint_has_the_stored_form() -> None:
    fields = "7\x1f2026-01-05\x1f-1250\x1fEXAMPLE STORE\x1f2"

    assert (
        fingerprint(7, _row(), 2) == "fp:" + hashlib.sha256(fields.encode()).hexdigest()
    )


@pytest.mark.parametrize(
    ("account_id", "row", "ordinal"),
    [
        (2, _row(), 1),
        (1, _row(day=6), 1),
        (1, _row(amount="-12.51"), 1),
        (1, _row(description="OTHER STORE"), 1),
        (1, _row(), 2),
    ],
)
def test_fingerprint_differs_by_each_content_field(
    account_id: int, row: NormalizedRow, ordinal: int
) -> None:
    assert fingerprint(account_id, row, ordinal) != fingerprint(1, _row(), 1)


def test_fingerprint_uses_txn_date_when_no_posting_date() -> None:
    assert fingerprint(1, _pdf_row(5), 1) == fingerprint(1, _row(5), 1)
    assert fingerprint(1, _pdf_row(6), 1) != fingerprint(1, _row(5), 1)


def test_fingerprint_ignores_description_case_and_spacing() -> None:
    assert fingerprint(1, _row(description="Coffee  Shop"), 1) == fingerprint(
        1, _row(description="COFFEE SHOP"), 1
    )


def test_assign_ordinals_numbers_identical_rows_in_file_order() -> None:
    rows = [_row(), _row(), _row(amount="-1.00"), _row()]

    assert assign_ordinals(rows) == [1, 2, 1, 3]


def test_assign_ordinals_restart_per_group() -> None:
    assert assign_ordinals([_row(5), _row(6)]) == [1, 1]


# File level


@pytest.fixture
def store(tmp_path: Path) -> FileStore:
    init_key(tmp_path / "key")
    return FileStore(tmp_path / "files", tmp_path / "key")


async def _register(
    session: AsyncSession,
    store: FileStore,
    household: Household,
    data: bytes = b"example",
    filename: str = "example.csv",
) -> tuple[SourceFile, str]:
    return await register_source_file(
        session, store, household.id, data, filename, "text/csv", "cli"
    )


async def _count(session: AsyncSession, model: type[Base]) -> int | None:
    return await session.scalar(select(func.count()).select_from(model))


@postgres
async def test_register_source_file_new_hash_creates_row_and_blob(
    session: AsyncSession, store: FileStore
) -> None:
    household = await make_household(session)

    source, outcome = await _register(session, store, household)

    assert outcome == "new"
    assert store.get(source.sha256) == b"example"
    assert source.blob_path is not None
    assert Path(source.blob_path).is_file()
    assert (source.original_filename, source.media_type, source.size_bytes) == (
        "example.csv",
        "text/csv",
        7,
    )
    assert source.uploaded_by == "cli"
    assert await _count(session, SourceFile) == 1
    assert await _count(session, ImportJob) == 0


@postgres
async def test_register_source_file_same_bytes_is_already_imported(
    session: AsyncSession, store: FileStore
) -> None:
    household = await make_household(session)
    first, _ = await _register(session, store, household)
    assert first.blob_path is not None
    modified = Path(first.blob_path).stat().st_mtime_ns

    again, outcome = await _register(session, store, household)

    assert outcome == "already_imported"
    assert again.id == first.id
    assert await _count(session, SourceFile) == 1
    assert Path(first.blob_path).stat().st_mtime_ns == modified


@postgres
async def test_register_source_file_same_bytes_other_household_is_new(
    session: AsyncSession, store: FileStore
) -> None:
    await _register(session, store, await make_household(session))

    _, outcome = await _register(session, store, await make_household(session))

    assert outcome == "new"
    assert await _count(session, SourceFile) == 2


@postgres
async def test_register_source_file_after_delete_is_restored(
    session: AsyncSession, store: FileStore
) -> None:
    household = await make_household(session)
    source, _ = await _register(session, store, household)
    store.delete(source.sha256)
    source.blob_path, source.deleted_at = None, datetime.now(UTC)
    await session.flush()

    again, outcome = await _register(session, store, household)

    assert outcome == "restored"
    assert again.id == source.id
    assert again.deleted_at is None
    assert again.blob_path is not None
    assert store.get(again.sha256) == b"example"
    assert await _count(session, Transaction) == 0


@postgres
async def test_register_source_file_renamed_copy_is_already_imported(
    session: AsyncSession, store: FileStore
) -> None:
    household = await make_household(session)
    await _register(session, store, household)

    _, outcome = await _register(session, store, household, filename="copy.csv")

    assert outcome == "already_imported"


# Rows


@dataclass
class Ledger:
    """One account that files of rows are imported into."""

    session: AsyncSession
    household: Household
    account: Account
    jobs: list[ImportJob] = field(default_factory=list[ImportJob])

    async def load(
        self,
        rows: Sequence[NormalizedRow],
        source_format: str = "csv",
        statement_id: int | None = None,
        statements: dict[date, int] | None = None,
    ) -> InsertCounts:
        """Import `rows` as a new file of `source_format`."""
        job = await make_import_job(
            self.session, self.account, source_format=source_format
        )
        self.jobs.append(job)
        return await insert_transactions(
            self.session,
            household_id=self.household.id,
            account=self.account,
            import_job=job,
            rows=rows,
            statement_id=statement_id,
            statement_for=(statements or {}).get,
        )

    async def transactions(self) -> list[Transaction]:
        query = select(Transaction).order_by(Transaction.id)
        result = await self.session.scalars(
            query.execution_options(populate_existing=True)
        )
        return list(result)

    async def raw_rows(self) -> list[RawTransaction]:
        query = select(RawTransaction).order_by(RawTransaction.id)
        return list(await self.session.scalars(query))


@pytest_asyncio.fixture
async def ledger(session: AsyncSession) -> Ledger:
    household = await make_household(session)
    return Ledger(session, household, await make_account(session, household))


@postgres
async def test_insert_transactions_writes_transaction_and_raw_row(
    ledger: Ledger,
) -> None:
    row = _row(
        category_hint="Dining",
        original_amount=Decimal("-10.00"),
        original_currency="EUR",
        transaction_type="refund",
        row_ref="7",
    )
    statement = await make_statement(ledger.session, ledger.account)

    counts = await ledger.load([row], statements={_day(5): statement.id})

    assert counts == InsertCounts(1, 0, 0, 0)
    (txn,) = await ledger.transactions()
    (raw,) = await ledger.raw_rows()
    assert (txn.amount_minor, txn.currency, txn.description, txn.merchant) == (
        -1250,
        "USD",
        "EXAMPLE STORE",
        "EXAMPLE STORE",
    )
    assert (txn.transaction_type, txn.status, txn.statement_id) == (
        "refund",
        "posted",
        statement.id,
    )
    assert txn.details == {
        "category_hint": "Dining",
        "original": {"amount_minor": -1000, "currency": "EUR"},
    }
    assert (raw.transaction_id, raw.source_format, raw.row_ref, raw.occurrence) == (
        txn.id,
        "csv",
        "7",
        1,
    )
    assert raw.columns == {"Description": "EXAMPLE STORE"}
    assert raw.fingerprint == fingerprint(ledger.account.id, row, 1)


@postgres
async def test_insert_transactions_without_statement_is_unassigned(
    ledger: Ledger,
) -> None:
    await ledger.load([_row()])

    (txn,) = await ledger.transactions()
    assert (txn.statement_id, txn.status) == (None, "unassigned")


@postgres
async def test_insert_transactions_skips_existing_fingerprints(
    ledger: Ledger,
) -> None:
    rows = [_row(), _row(), _row(6, issuer_txn_id="ABC")]

    await ledger.load(rows)
    counts = await ledger.load(rows)

    assert counts == InsertCounts(0, 0, 3, 0)
    assert len(await ledger.transactions()) == 3
    assert len(await ledger.raw_rows()) == 3


@postgres
async def test_repeated_issuer_id_in_one_file_is_a_duplicate(ledger: Ledger) -> None:
    counts = await ledger.load([_row(issuer_txn_id="A"), _row(issuer_txn_id="A")])

    assert counts == InsertCounts(1, 0, 1, 0)


@postgres
async def test_overlapping_ranges_create_no_duplicates(ledger: Ledger) -> None:
    def rows(first: int, last: int) -> list[NormalizedRow]:
        return [
            _row(day)
            for day in range(first, last + 1)
            for _ in range(2 if 10 <= day <= 20 else 1)
        ]

    await ledger.load(rows(1, 20))
    await ledger.load(rows(10, 30))

    assert len(await ledger.transactions()) == len(rows(1, 30))
    assert not ledger.jobs[-1].exceptions


@postgres
async def test_same_day_repeat_purchases_stay_distinct(ledger: Ledger) -> None:
    await ledger.load([_row(), _row()])
    assert len(await ledger.transactions()) == 2

    await ledger.load([_row(), _row(), _row(9)])

    assert len(await ledger.transactions()) == 3


# Collisions within one format


def _between(*rows: NormalizedRow) -> list[NormalizedRow]:
    """`rows` with a row on an earlier and a later date, so none is at an edge."""
    return [_row(1, "-1.00"), *rows, _row(20, "-2.00")]


@postgres
async def test_collision_with_matching_counts_dedupes(ledger: Ledger) -> None:
    await ledger.load(_between(_row(), _row()))

    counts = await ledger.load(_between(_row(), _row()))

    assert counts == InsertCounts(0, 0, 4, 0)
    assert len(await ledger.transactions()) == 4
    assert not ledger.jobs[-1].exceptions


@postgres
async def test_collision_with_fewer_existing_inserts_extra_as_review(
    ledger: Ledger,
) -> None:
    await ledger.load(_between(_row()))

    counts = await ledger.load(_between(_row(), _row()))

    assert counts == InsertCounts(1, 0, 3, 1)
    assert [t.status for t in await ledger.transactions()].count("review") == 1
    assert ledger.jobs[-1].exceptions == [
        {
            "kind": "ordinal_mismatch",
            "fingerprint": fingerprint(ledger.account.id, _row(), 1),
            "existing": 1,
            "incoming": 2,
        }
    ]


@postgres
async def test_collision_with_more_existing_inserts_nothing_new_but_records_exception(
    ledger: Ledger,
) -> None:
    await ledger.load(_between(_row(), _row()))

    counts = await ledger.load(_between(_row()))

    assert counts == InsertCounts(0, 0, 3, 0)
    assert len(await ledger.transactions()) == 4
    await ledger.session.refresh(ledger.jobs[-1])
    (exception,) = ledger.jobs[-1].exceptions
    assert exception["kind"] == "ordinal_mismatch"
    assert (exception["existing"], exception["incoming"]) == (2, 1)


@pytest.mark.parametrize("edge", [[_row(5), _row(9)], [_row(1), _row(5)]])
@postgres
async def test_collision_with_more_existing_at_an_edge_date_is_silent(
    ledger: Ledger, edge: list[NormalizedRow]
) -> None:
    await ledger.load([_row(1), _row(5), _row(5), _row(9)])

    await ledger.load(edge)

    assert not ledger.jobs[-1].exceptions


@postgres
async def test_collision_counts_more_existing_than_one_probe(ledger: Ledger) -> None:
    await ledger.load(_between(*[_row()] * 9))

    await ledger.load(_between(_row()))

    (exception,) = ledger.jobs[-1].exceptions
    assert (exception["existing"], exception["incoming"]) == (9, 1)


@postgres
async def test_collision_never_deletes_or_updates_existing_rows(
    ledger: Ledger,
) -> None:
    async def snapshot() -> list[list[tuple[object, ...]]]:
        return [
            [
                tuple(row)
                for row in await ledger.session.execute(
                    select(model.__table__).order_by(model.id)
                )
            ]
            for model in (Transaction, RawTransaction)
        ]

    await ledger.load(_between(_row()))
    before = await snapshot()
    await ledger.load(_between(_row(), _row()))
    await ledger.load(_between())

    after = await snapshot()
    for old, new in zip(before, after, strict=True):
        assert new[: len(old)] == old


@postgres
async def test_collision_within_one_file_is_not_a_mismatch(ledger: Ledger) -> None:
    counts = await ledger.load(_between(_row(), _row(), _row()))

    assert counts == InsertCounts(5, 0, 0, 0)
    assert not ledger.jobs[-1].exceptions


# Matching across formats


@postgres
async def test_pdf_after_csv_matches_every_row(ledger: Ledger) -> None:
    await ledger.load([_card_row(3), _card_row(5), _card_row(5)])
    statement = await make_statement(ledger.session, ledger.account)

    counts = await ledger.load(
        [_pdf_row(3), _pdf_row(5), _pdf_row(5)], "pdf", statement.id
    )

    assert counts == InsertCounts(0, 3, 0, 0)
    transactions = await ledger.transactions()
    assert len(transactions) == 3
    assert {(t.statement_id, t.status) for t in transactions} == {
        (statement.id, "posted")
    }
    raw = await ledger.raw_rows()
    for txn in transactions:
        assert sorted(r.source_format for r in raw if r.transaction_id == txn.id) == [
            "csv",
            "pdf",
        ]


@postgres
async def test_csv_after_pdf_fills_posting_date(ledger: Ledger) -> None:
    statement = await make_statement(ledger.session, ledger.account)
    await ledger.load([_pdf_row(3), _pdf_row(5)], "pdf", statement.id)
    before = [t.id for t in await ledger.transactions()]

    counts = await ledger.load([_card_row(3), _card_row(5)])

    assert counts == InsertCounts(0, 2, 0, 0)
    transactions = await ledger.transactions()
    assert [t.id for t in transactions] == before
    assert [(t.posting_date, t.ledger_date) for t in transactions] == [
        (_day(5), _day(5)),
        (_day(7), _day(7)),
    ]
    assert {t.statement_id for t in transactions} == {statement.id}


@postgres
async def test_matched_row_takes_the_statement_of_its_posting_date(
    ledger: Ledger,
) -> None:
    await ledger.load([_pdf_row()], "pdf")
    statement = await make_statement(ledger.session, ledger.account)

    await ledger.load([_card_row()], statements={_day(7): statement.id})

    (txn,) = await ledger.transactions()
    assert (txn.statement_id, txn.status) == (statement.id, "posted")


@postgres
async def test_cross_format_match_ignores_description(ledger: Ledger) -> None:
    await ledger.load([_card_row(description="EXAMPLE STORE")])

    counts = await ledger.load(
        [_pdf_row(description="EXMPL STR 42 SPRINGFIELD")], "pdf"
    )

    assert counts.rows_matched == 1


@postgres
async def test_cross_format_count_mismatch_goes_to_review(ledger: Ledger) -> None:
    await ledger.load([_card_row(), _card_row()])

    counts = await ledger.load([_pdf_row(), _pdf_row(), _pdf_row()], "pdf")

    assert counts == InsertCounts(3, 0, 0, 3)
    assert [t.status for t in await ledger.transactions()][2:] == ["review"] * 3
    assert ledger.jobs[-1].exceptions == [
        {
            "kind": "format_mismatch",
            "key": {"amount_minor": -1250, "date": "2026-01-05"},
            "existing": 2,
            "incoming": 3,
        }
    ]


@postgres
async def test_cross_format_never_matches_a_transaction_twice(ledger: Ledger) -> None:
    await ledger.load(_between(_card_row(5), _card_row(6)))
    await ledger.load([_pdf_row(5), _pdf_row(6)], "pdf")
    count = len(await ledger.transactions())

    counts = await ledger.load([_card_row(5), _card_row(6), _row(20, "-2.00")])

    assert counts == InsertCounts(0, 0, 3, 0)
    assert len(await ledger.transactions()) == count


@postgres
async def test_cross_format_match_never_changes_amount_or_category(
    ledger: Ledger,
) -> None:
    await ledger.load([replace(_card_row(), description="FIRST", merchant="FIRST")])
    (txn,) = await ledger.transactions()
    txn.details = {}
    await ledger.session.flush()
    kept = (txn.amount_minor, txn.description, txn.merchant, txn.category_id)

    pdf = _row(
        txn_date=_day(5),
        posting_date=None,
        description="SECOND",
        category_hint="Dining",
        transaction_type="fee",
    )
    await ledger.load([pdf], "pdf")

    (txn,) = await ledger.transactions()
    assert (txn.amount_minor, txn.description, txn.merchant, txn.category_id) == kept
    assert txn.transaction_type == "purchase"
    assert txn.details == {"category_hint": "Dining"}


@postgres
async def test_match_keeps_a_hint_and_fills_an_unknown_type(ledger: Ledger) -> None:
    await ledger.load(
        [
            _row(
                txn_date=_day(5),
                category_hint="Dining",
                transaction_type="other",
            )
        ]
    )

    pdf = _row(txn_date=_day(5), posting_date=None, category_hint="Travel")
    await ledger.load([pdf], "pdf")

    (txn,) = await ledger.transactions()
    assert txn.transaction_type == "purchase"
    assert txn.details == {"category_hint": "Dining"}


@postgres
async def test_cross_format_matches_a_date_one_day_off(ledger: Ledger) -> None:
    await ledger.load([_card_row(5)])

    counts = await ledger.load([_pdf_row(6)], "pdf")

    assert counts == InsertCounts(0, 1, 0, 0)
    (txn,) = await ledger.transactions()
    assert txn.txn_date == _day(5)


@postgres
async def test_near_date_matches_only_without_an_exact_date(ledger: Ledger) -> None:
    await ledger.load([_card_row(5), _card_row(10)])

    counts = await ledger.load([_pdf_row(5), _pdf_row(6), _pdf_row(11)], "pdf")

    # Day 5 is exact, day 6 has only the taken candidate, day 11 is one day off.
    assert counts == InsertCounts(1, 2, 0, 0)


@postgres
async def test_near_date_that_is_not_one_to_one_is_new(ledger: Ledger) -> None:
    await ledger.load([_card_row(5)])

    counts = await ledger.load([_pdf_row(4), _pdf_row(6)], "pdf")

    assert counts == InsertCounts(2, 0, 0, 0)
    assert {t.status for t in await ledger.transactions()} == {"unassigned"}
    assert not ledger.jobs[-1].exceptions


@postgres
async def test_import_makes_a_bounded_number_of_queries(
    ledger: Ledger, migrated: PostgresSchema
) -> None:
    csv = [_card_row(day % 20 + 1, f"-{day}.00") for day in range(3000)]
    pdf = [_pdf_row(day % 20 + 1, f"-{day}.00") for day in range(3000)]
    statements: list[str] = []

    def record(*args: Any) -> None:
        statements.append(args[2])

    engine = migrated.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        await ledger.load(csv)
        first = len(statements)
        assert (await ledger.load(pdf, "pdf")).rows_matched == 3000
        second = len(statements) - first
        assert (await ledger.load(csv)).rows_duplicate == 3000
        third = len(statements) - first - second
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert max(first, second, third) <= 30


@postgres
async def test_match_keeps_a_type_set_by_hand(ledger: Ledger) -> None:
    await ledger.load([_row(txn_date=_day(5), transaction_type="other")])
    (txn,) = await ledger.transactions()
    txn.details = {"type_source": "manual"}
    await ledger.session.flush()

    await ledger.load([_pdf_row()], "pdf")

    (txn,) = await ledger.transactions()
    assert txn.transaction_type == "other"
