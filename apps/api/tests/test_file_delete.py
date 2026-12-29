"""`spendlens file delete`."""

import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_household,
    make_import_job,
    make_tag,
    tag_transaction,
)
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.cli import main
from spendlens_api.db.models import (
    AuditEvent,
    SourceFile,
    Transaction,
    TransactionTag,
)
from spendlens_api.ingest.base import RawRow
from spendlens_api.ingest.dedup import insert_transactions, register_source_file
from spendlens_api.ingest.normalize import normalize_rows
from spendlens_api.ingest.storage import FileStore, init_key

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FileStore:
    key_file, storage_dir = tmp_path / "key", tmp_path / "files"
    init_key(key_file)
    monkeypatch.setenv("SPENDLENS_KEY_FILE", str(key_file))
    monkeypatch.setenv("SPENDLENS_STORAGE_DIR", str(storage_dir))
    return FileStore(storage_dir, key_file)


@pytest_asyncio.fixture
async def stored(
    cli_database: PostgresSchema, session: AsyncSession, store: FileStore
) -> SourceFile:
    """A stored file with one imported transaction, committed."""
    household = await make_household(session)
    account = await make_account(session, household)
    source, _ = await register_source_file(
        session, store, household.id, b"example", "example.csv", "text/csv", None
    )
    job = await make_import_job(session, account, source_file_id=source.id)
    row = RawRow(
        row_ref="1",
        columns={},
        txn_date=date(2026, 1, 5),
        posting_date=None,
        amount=Decimal("-12.50"),
        description="EXAMPLE STORE",
        issuer_txn_id=None,
        pending=False,
        transaction_type="purchase",
        original_amount=None,
        original_currency=None,
    )
    await insert_transactions(
        session,
        household_id=household.id,
        account=account,
        import_job=job,
        rows=normalize_rows([row], "USD")[0],
        statement_id=None,
        statement_for=lambda _: None,
    )
    await session.commit()
    return source


async def _run(*args: str) -> int:
    return await asyncio.to_thread(main, list(args))


async def _reload(session: AsyncSession, source: SourceFile) -> SourceFile:
    await session.refresh(source)
    return source


async def test_delete_file_removes_blob_and_marks_row(
    session: AsyncSession, store: FileStore, stored: SourceFile
) -> None:
    assert await _run("file", "delete", stored.sha256, "--yes") == 0

    assert not store.exists(stored.sha256)
    source = await _reload(session, stored)
    assert source.blob_path is None
    assert source.deleted_at is not None


async def _ledger(session: AsyncSession) -> list[tuple[object, ...]]:
    rows = await session.execute(select(Transaction.__table__))
    return [tuple(row) for row in rows]


async def test_delete_file_keeps_transactions(
    session: AsyncSession, stored: SourceFile
) -> None:
    before = await _ledger(session)

    assert await _run("file", "delete", stored.sha256, "--yes") == 0

    assert before
    assert await _ledger(session) == before


async def test_delete_file_keeps_tags(
    session: AsyncSession, stored: SourceFile
) -> None:
    row = (await session.scalars(select(Transaction))).one()
    tag = await make_tag(session, row.household_id)
    await tag_transaction(session, row, tag)
    await session.commit()

    assert await _run("file", "delete", stored.sha256, "--yes") == 0

    links = await session.execute(
        select(TransactionTag.transaction_id, TransactionTag.tag_id)
    )
    assert links.tuples().all() == [(row.id, tag.id)]


async def test_delete_file_writes_audit_event(
    session: AsyncSession, stored: SourceFile
) -> None:
    assert await _run("file", "delete", stored.sha256, "--yes") == 0

    event = (await session.scalars(select(AuditEvent))).one()
    assert (event.entity_type, event.entity_id, event.reason, event.actor) == (
        "source_file",
        stored.id,
        "user delete",
        "cli",
    )


async def test_delete_file_twice_writes_one_audit_event(
    session: AsyncSession, stored: SourceFile, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await _run("file", "delete", stored.sha256, "--yes") == 0

    assert await _run("file", "delete", stored.sha256, "--yes") != 0

    assert "already deleted" in capsys.readouterr().err
    assert len((await session.scalars(select(AuditEvent))).all()) == 1


async def test_delete_file_without_yes_changes_nothing(
    session: AsyncSession, store: FileStore, stored: SourceFile
) -> None:
    assert await _run("file", "delete", stored.sha256) != 0

    assert store.exists(stored.sha256)
    source = await _reload(session, stored)
    assert source.blob_path is not None
    assert source.deleted_at is None
    assert not (await session.scalars(select(AuditEvent))).all()


async def test_delete_unknown_hash_exits_nonzero(
    stored: SourceFile, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await _run("file", "delete", "0" * 64, "--yes") != 0

    assert "not found" in capsys.readouterr().err
