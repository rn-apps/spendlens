"""`import_file` and `spendlens import`."""

import asyncio
import json
import re
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from factories import make_account, make_household
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from test_chase_pdf import build_pdf, pages

from spendlens_api.cli import main
from spendlens_api.db.models import (
    Account,
    Base,
    Household,
    ImportJob,
    RawTransaction,
    SourceFile,
    Statement,
    Transaction,
)
from spendlens_api.ingest.base import ParseResult, ParserKey, get_parser
from spendlens_api.ingest.pipeline import ImportRefused, ImportResult, import_file
from spendlens_api.ingest.storage import FileStore, init_key

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

FIXTURES = Path(__file__).parent / "fixtures" / "chase"
COUNTS = (
    "rows_read",
    "rows_new",
    "rows_matched",
    "rows_duplicate",
    "rows_skipped",
    "rows_review",
)
TABLES: tuple[type[Base], ...] = (
    SourceFile,
    ImportJob,
    Statement,
    RawTransaction,
    Transaction,
)


def _csv(name: str = "card") -> bytes:
    return (FIXTURES / f"{name}-2026-10.csv").read_bytes()


def _pdf(name: str = "card") -> bytes:
    return build_pdf(pages(name))


def _expected(name: str = "card") -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}-2026-10.expected.json").read_text())


def _rows(data: bytes, *keep: int) -> bytes:
    """The header of a CSV and its data lines numbered `keep`, from 1."""
    lines = data.splitlines(keepends=True)
    return b"".join([lines[0], *(lines[number] for number in keep)])


class Ledger:
    """A household with one account, and a store to import into."""

    def __init__(
        self, schema: PostgresSchema, session: AsyncSession, directory: Path
    ) -> None:
        self.session = session
        self.factory = async_sessionmaker(schema.engine)
        self.key_file = directory / "key"
        self.storage_dir = directory / "files"
        init_key(self.key_file)
        self.store = FileStore(self.storage_dir, self.key_file)
        self.household: Household
        self.account: Account

    async def setup(self, **account: Any) -> None:
        self.household = await make_household(self.session)
        values: dict[str, Any] = {
            "institution": "chase",
            "account_type": "credit_card",
            "last4": "1234",
        }
        self.account = await make_account(
            self.session, self.household, **(values | account)
        )
        await self.session.commit()

    async def load(
        self, data: bytes, filename: str, account_id: int | None = None
    ) -> ImportResult:
        return await import_file(
            self.factory,
            self.store,
            self.household.id,
            account_id or self.account.id,
            data,
            filename,
        )

    async def all[M: Base](self, model: type[M]) -> Sequence[M]:
        self.session.expunge_all()
        found = (await self.session.scalars(select(model))).all()
        await self.session.commit()
        return found

    async def counts(self) -> list[int]:
        found = [
            await self.session.scalar(select(func.count()).select_from(model)) or 0
            for model in TABLES
        ]
        await self.session.commit()
        return found

    def blobs(self) -> list[Path]:
        return [path for path in self.storage_dir.rglob("*") if path.is_file()]


@pytest.fixture
def ledger(migrated: PostgresSchema, session: AsyncSession, tmp_path: Path) -> Ledger:
    return Ledger(migrated, session, tmp_path)


def _sums(transactions: Sequence[Transaction]) -> tuple[int, int]:
    amounts = [txn.amount_minor for txn in transactions]
    return -sum(a for a in amounts if a < 0), sum(a for a in amounts if a > 0)


async def test_import_csv_writes_source_job_raw_and_transactions(ledger: Ledger):
    await ledger.setup()
    wanted = _expected()["csv"]

    result = await ledger.load(_csv(), "card.csv")

    assert result.outcome == "imported"
    assert (result.rows_read, result.rows_new) == (9, 9)
    (source,) = await ledger.all(SourceFile)
    assert (source.original_filename, source.media_type) == ("card.csv", "text/csv")
    (job,) = await ledger.all(ImportJob)
    assert result.import_job_id == job.id
    assert (job.status, job.parser_name, job.parser_version, job.source_format) == (
        "succeeded",
        "chase-credit_card-csv",
        "1",
        "csv",
    )
    assert (job.rows_read, job.rows_new) == (9, 9)
    assert job.finished_at is not None
    assert len(await ledger.all(RawTransaction)) == wanted["row_count"]
    transactions = await ledger.all(Transaction)
    assert len(transactions) == wanted["row_count"]
    assert _sums(transactions) == (
        wanted["debit_sum_minor"],
        wanted["credit_sum_minor"],
    )


async def test_import_stores_encrypted_original(ledger: Ledger):
    await ledger.setup()

    await ledger.load(_csv(), "card.csv")

    (blob,) = ledger.blobs()
    assert blob.read_bytes() != _csv()
    assert ledger.store.get(blob.name) == _csv()


async def _assert_statement_holds_all(ledger: Ledger) -> None:
    (statement,) = await ledger.all(Statement)
    summary = _expected()["summary"]
    for name in ("account_last4", "period_start", "period_end"):
        del summary[name]
    assert statement.summary == summary
    assert (statement.period_start, statement.period_end) == (
        date(2026, 9, 17),
        date(2026, 10, 16),
    )
    transactions = await ledger.all(Transaction)
    assert len(transactions) == 9
    assert {(t.statement_id, t.status) for t in transactions} == {
        (statement.id, "posted")
    }


async def test_import_pdf_writes_statement_and_assigns_rows(ledger: Ledger):
    await ledger.setup()
    await ledger.load(_csv(), "card.csv")

    result = await ledger.load(_pdf(), "card.pdf")

    assert (result.rows_new, result.rows_matched) == (0, 9)
    await _assert_statement_holds_all(ledger)


async def test_import_pdf_before_csv_assigns_rows_on_csv_import(ledger: Ledger):
    await ledger.setup()
    await ledger.load(_pdf(), "card.pdf")

    result = await ledger.load(_csv(), "card.csv")

    assert (result.rows_new, result.rows_matched) == (0, 9)
    await _assert_statement_holds_all(ledger)


async def test_import_pdf_alone_writes_statement_and_its_rows(ledger: Ledger):
    await ledger.setup()

    await ledger.load(_pdf(), "statement")

    (statement,) = await ledger.all(Statement)
    transactions = await ledger.all(Transaction)
    assert len(transactions) == _expected()["pdf"]["row_count"]
    assert {(t.statement_id, t.status, t.posting_date) for t in transactions} == {
        (statement.id, "posted", None)
    }
    (source,) = await ledger.all(SourceFile)
    assert source.media_type == "application/pdf"


async def test_import_rows_outside_any_statement_stay_unassigned(ledger: Ledger):
    await ledger.setup()
    await ledger.load(_pdf(), "card.pdf")
    later = b"11/02/2026,11/03/2026,LATE SHOP,Shopping,Sale,-1.00,\n"

    await ledger.load(_csv() + later, "card.csv")

    outside = [t for t in await ledger.all(Transaction) if t.statement_id is None]
    assert [(t.description, t.status) for t in outside] == [("LATE SHOP", "unassigned")]


async def test_import_csv_row_takes_the_latest_statement_that_holds_it(
    ledger: Ledger,
):
    await ledger.setup()
    await ledger.load(_pdf(), "card.pdf")
    (first,) = await ledger.all(Statement)
    later = Statement(
        household_id=ledger.household.id,
        account_id=ledger.account.id,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 11, 30),
        source_file_id=first.source_file_id,
    )
    ledger.session.add(later)
    await ledger.session.commit()
    row = b"10/12/2026,10/12/2026,LATE SHOP,Shopping,Sale,-1.00,\n"

    await ledger.load(_rows(_csv()) + row, "card.csv")

    (found,) = [
        t for t in await ledger.all(Transaction) if t.description == "LATE SHOP"
    ]
    statements = await ledger.all(Statement)
    newest = max(statements, key=lambda s: s.period_start)
    assert found.statement_id == newest.id


async def test_import_same_file_twice_is_noop(ledger: Ledger):
    await ledger.setup()
    await ledger.load(_csv(), "card.csv")
    before = await ledger.counts()

    result = await ledger.load(_csv(), "card.csv")

    assert result == ImportResult("already_imported")
    assert await ledger.counts() == before


async def test_import_deleted_file_is_restored_without_rows(ledger: Ledger):
    await ledger.setup()
    await ledger.load(_csv(), "card.csv")
    (source,) = await ledger.all(SourceFile)
    ledger.store.delete(source.sha256)
    source.deleted_at, source.blob_path = source.uploaded_at, None
    ledger.session.add(source)
    await ledger.session.commit()
    before = await ledger.counts()

    result = await ledger.load(_csv(), "card.csv")

    assert result == ImportResult("restored")
    assert await ledger.counts() == before
    assert len(ledger.blobs()) == 1


async def test_import_overlapping_csv_creates_no_duplicates(ledger: Ledger):
    await ledger.setup()
    await ledger.load(_rows(_csv(), 1, 2, 3, 4, 5, 6), "early.csv")

    result = await ledger.load(_rows(_csv(), 4, 5, 6, 7, 8, 9), "late.csv")

    assert (result.rows_new, result.rows_duplicate) == (3, 3)
    assert len(await ledger.all(Transaction)) == 9


async def test_import_failure_rolls_back_rows_and_records_failed_job(
    ledger: Ledger, monkeypatch: pytest.MonkeyPatch
):
    await ledger.setup()
    parser = get_parser(ParserKey("chase", "credit_card", "csv"))
    parse = parser.parse

    def fail_midway(data: bytes) -> ParseResult:
        parse(data)
        raise RuntimeError("stopped midway")

    with monkeypatch.context() as patched:
        patched.setattr(parser, "parse", fail_midway)
        with pytest.raises(RuntimeError, match="stopped midway"):
            await ledger.load(_csv(), "card.csv")

    assert await ledger.all(Transaction) == []
    assert await ledger.all(RawTransaction) == []
    (job,) = await ledger.all(ImportJob)
    assert (job.status, job.parser_name) == ("failed", "chase-credit_card-csv")
    (source,) = await ledger.all(SourceFile)
    assert source.deleted_at is not None
    assert ledger.blobs() == []

    retried = await ledger.load(_csv(), "card.csv")

    assert (retried.outcome, retried.rows_new) == ("imported", 9)
    assert len(ledger.blobs()) == 1


async def test_import_failure_after_writing_rows_rolls_them_back(
    ledger: Ledger, monkeypatch: pytest.MonkeyPatch
):
    await ledger.setup()

    def refuse(*args: object, **kwargs: object) -> None:
        raise RuntimeError("after the rows")

    monkeypatch.setattr("spendlens_api.ingest.pipeline.ImportResult", refuse)

    with pytest.raises(RuntimeError):
        await ledger.load(_pdf(), "card.pdf")

    assert await ledger.all(Transaction) == []
    assert await ledger.all(Statement) == []
    assert [job.status for job in await ledger.all(ImportJob)] == ["failed"]


@pytest.mark.parametrize("previous", [None, ["1234"]])
async def test_import_checks_the_statement_account_number(
    ledger: Ledger, previous: list[str] | None
):
    details = {"previous_last4": previous} if previous else {}
    await ledger.setup(last4="9999", details=details)

    if previous:
        assert (await ledger.load(_pdf(), "card.pdf")).rows_new == 9
        return
    with pytest.raises(ImportRefused, match="the file is for account ending 1234"):
        await ledger.load(_pdf(), "card.pdf")

    assert await ledger.counts() == [1, 1, 0, 0, 0]
    assert ledger.blobs() == []


@pytest.mark.parametrize(
    ("closed", "data", "filename", "accepted"),
    [
        (date(2026, 10, 16), _csv(), "card.csv", True),
        (date(2026, 10, 15), _csv(), "card.csv", False),
        (date(2026, 10, 16), _pdf(), "card.pdf", True),
        (date(2026, 10, 15), _pdf(), "card.pdf", False),
    ],
)
async def test_import_closed_account_refuses_later_files(
    ledger: Ledger, closed: date, data: bytes, filename: str, accepted: bool
):
    await ledger.setup(closed_on=closed)

    if accepted:
        assert (await ledger.load(data, filename)).rows_new == 9
        return
    with pytest.raises(ImportRefused, match="closed"):
        await ledger.load(data, filename)
    assert await ledger.all(Transaction) == []


async def test_import_refuses_a_pdf_that_is_not_a_statement(ledger: Ledger):
    await ledger.setup()

    with pytest.raises(ImportRefused, match="not a statement this parser can read"):
        await ledger.load(build_pdf([["Hello"]]), "letter.csv")

    assert [job.status for job in await ledger.all(ImportJob)] == ["failed"]


async def test_import_refuses_another_households_account(ledger: Ledger):
    await ledger.setup()
    other = await make_household(ledger.session)
    account = await make_account(ledger.session, other, institution="chase")
    await ledger.session.commit()

    with pytest.raises(ImportRefused, match="no account"):
        await ledger.load(_csv(), "card.csv", account.id)

    assert await ledger.counts() == [0, 0, 0, 0, 0]
    assert ledger.blobs() == []


@pytest.fixture
def cli(
    cli_database: PostgresSchema, ledger: Ledger, monkeypatch: pytest.MonkeyPatch
) -> Ledger:
    """The ledger, with the CLI reading its database and store."""
    monkeypatch.setenv("SPENDLENS_STORAGE_DIR", str(ledger.storage_dir))
    monkeypatch.setenv("SPENDLENS_KEY_FILE", str(ledger.key_file))
    return ledger


async def _run(account_id: int, *files: Path) -> int:
    args = ["import", *map(str, files), "--account", str(account_id)]
    return await asyncio.to_thread(main, args)


def _file(directory: Path, name: str, data: bytes) -> Path:
    path = directory / name
    path.write_bytes(data)
    return path


async def test_import_cli_prints_counts(
    cli: Ledger, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    await cli.setup()

    assert await _run(cli.account.id, _file(tmp_path, "card.csv", _csv())) == 0

    lines = capsys.readouterr().out.splitlines()
    wanted = dict.fromkeys(COUNTS, 0) | {"rows_read": 9, "rows_new": 9}
    assert lines == [f"{name}: {wanted[name]}" for name in COUNTS]


async def test_import_cli_same_file_twice_says_already_imported(
    cli: Ledger, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    await cli.setup()
    path = _file(tmp_path, "card.csv", _csv())
    assert await _run(cli.account.id, path) == 0
    before = await cli.counts()
    capsys.readouterr()

    assert await _run(cli.account.id, path) == 0

    assert capsys.readouterr().out.strip() == "already imported"
    assert await cli.counts() == before


async def test_import_cli_reports_a_failed_file_and_imports_the_rest(
    cli: Ledger, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    await cli.setup()
    bad = _file(tmp_path, "bad.csv", b"Nothing\n1\n")
    good = _file(tmp_path, "card.csv", _csv())

    assert await _run(cli.account.id, bad, tmp_path / "absent.csv", good) == 1

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "card.csv: imported, 9 new, 0 matched, 0 duplicate, 0 skipped, 0 review"
    ]
    assert "bad.csv: missing required columns" in captured.err
    assert "absent.csv: " in captured.err


async def test_import_cli_rejects_file_with_no_parser(
    cli: Ledger, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    await cli.setup()

    assert await _run(cli.account.id, _file(tmp_path, "card.ofx", b"OFX")) != 0

    assert "chase-credit_card-csv" in capsys.readouterr().err
    assert await cli.counts() == [0, 0, 0, 0, 0]
    assert cli.blobs() == []


async def test_import_cli_rejects_account_of_other_household(
    cli: Ledger, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    await cli.setup()
    path = _file(tmp_path, "card.csv", _csv())
    other = await make_household(cli.session)
    account = await make_account(cli.session, other, institution="chase")
    await cli.session.commit()

    assert await _run(account.id, path) != 0

    assert "more than one household" in capsys.readouterr().err
    assert await cli.counts() == [0, 0, 0, 0, 0]


async def test_import_never_prints_or_stores_full_account_numbers(
    cli: Ledger, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    await cli.setup(account_type="checking")
    number = "000000001234"
    assert number in (FIXTURES / "checking-2026-10.pdf.txt").read_text()
    files = [
        _file(tmp_path, "checking.csv", _csv("checking")),
        _file(tmp_path, "checking.pdf", _pdf("checking")),
    ]

    assert await _run(cli.account.id, *files) == 0

    captured = capsys.readouterr()
    stored = [t.description for t in await cli.all(Transaction)]
    stored += [json.dumps(r.columns) for r in await cli.all(RawTransaction)]
    assert stored
    for text in (*stored, captured.out, captured.err):
        assert number not in text
        assert not re.search(r"\d{9,}", text)
