"""Importing one file: store it, parse it and write it to the ledger."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import PurePath
from typing import Literal, cast

from rn_forge.commons.exceptions import AppException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    ImportJob,
    SourceFile,
    Statement,
    Transaction,
)
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ingest import (
    parsers,  # noqa: F401  # pyright: ignore[reportUnusedImport] - registers the parsers
)
from spendlens_api.ingest.base import (
    AccountLike,
    Parser,
    ParseResult,
    StatementSummary,
    parser_for,
    parser_names,
)
from spendlens_api.ingest.dedup import insert_transactions, register_source_file
from spendlens_api.ingest.normalize import normalize_rows
from spendlens_api.ingest.storage import FileStore

__all__ = ["ImportRefused", "ImportResult", "import_file"]

SessionFactory = Callable[[], AsyncSession]

_MEDIA_TYPES = {
    ".csv": "text/csv",
    ".pdf": "application/pdf",
    ".ofx": "application/x-ofx",
    ".qfx": "application/vnd.intu.qfx",
}


class ImportRefused(AppException):
    """The file cannot be imported into the account."""


@dataclass(frozen=True)
class ImportResult:
    """What one import did.

    Only an `imported` outcome has a job and counts. `already_imported` means
    the household has the file; `restored` means its deleted original was
    stored again, its ledger rows having stayed.
    """

    outcome: Literal["imported", "already_imported", "restored"]
    import_job_id: int | None = None
    rows_read: int = 0
    rows_new: int = 0
    rows_matched: int = 0
    rows_duplicate: int = 0
    rows_skipped: int = 0
    rows_review: int = 0


def _media_type(data: bytes, filename: str) -> str:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    suffix = PurePath(filename).suffix.lower()
    return _MEDIA_TYPES.get(suffix, "application/octet-stream")


def _parser(account: Account, media_type: str) -> Parser:
    try:
        # Pyright does not read a mapped column as the protocol's `str`.
        return parser_for(cast("AccountLike", account), media_type)
    except KeyError, ValueError:
        raise ImportRefused(
            "no parser for a {} file of a {} {} account; known parsers: {}",
            media_type,
            account.institution,
            account.account_type,
            ", ".join(parser_names()),
        ) from None


def _check(account: Account, parsed: ParseResult, source_format: str) -> None:
    """Refuse a file that does not belong in `account`."""
    summary = parsed.summary
    if source_format == "pdf" and summary is None and not parsed.rows:
        raise ImportRefused("not a statement this parser can read")
    if summary and summary.account_last4:
        known = [account.last4, *account.details.get("previous_last4", [])]
        if summary.account_last4 not in known:
            raise ImportRefused(
                "the file is for account ending {}", summary.account_last4
            )
    if account.closed_on is None:
        return
    if summary:
        last = summary.period_end
    else:
        dates = (row.posting_date or row.txn_date for row in parsed.rows)
        last = max((day for day in dates if day), default=None)
    if last and last > account.closed_on:
        raise ImportRefused(
            "the account was closed on {}; the file runs to {}",
            account.closed_on,
            last,
        )


async def _save_statement(
    session: AsyncSession,
    account: Account,
    source_file_id: int,
    summary: StatementSummary,
) -> Statement:
    """Insert or update the period's statement and give it the waiting rows."""
    statement = await session.scalar(
        select(Statement).where(
            Statement.household_id == account.household_id,
            Statement.account_id == account.id,
            Statement.period_start == summary.period_start,
            Statement.period_end == summary.period_end,
        )
    )
    if statement is None:
        statement = Statement(
            household_id=account.household_id,
            account_id=account.id,
            period_start=summary.period_start,
            period_end=summary.period_end,
        )
        session.add(statement)
    statement.summary = {**summary.fields, **summary.extra}
    statement.source_file_id = source_file_id
    await session.flush()
    waiting = await session.scalars(
        select(Transaction).where(
            Transaction.household_id == account.household_id,
            Transaction.account_id == account.id,
            Transaction.status == "unassigned",
            Transaction.posting_date.between(summary.period_start, summary.period_end),
        )
    )
    for txn in waiting:
        txn.statement_id = statement.id
        txn.status = "posted"
    await session.flush()
    return statement


async def _statement_lookup(
    session: AsyncSession, account: Account
) -> Callable[[date], int | None]:
    """The account's statement for a posting date, latest period start first."""
    statements = (
        await session.scalars(
            select(Statement)
            .where(
                Statement.household_id == account.household_id,
                Statement.account_id == account.id,
            )
            .order_by(Statement.period_start.desc(), Statement.period_end.desc())
        )
    ).all()
    periods = [(s.period_start, s.period_end, s.id) for s in statements]

    def holding(day: date) -> int | None:
        return next(
            (found for start, end, found in periods if start <= day <= end), None
        )

    return holding


async def _import(
    session: AsyncSession,
    account: Account,
    source: SourceFile,
    parser: Parser,
    data: bytes,
) -> ImportResult:
    job = ImportJob(
        household_id=account.household_id,
        source_file_id=source.id,
        account_id=account.id,
        parser_name=parser.name,
        parser_version=parser.version,
        source_format=parser.key.source_format,
        status="running",
        started_at=datetime.now(UTC),
    )
    session.add(job)
    await session.flush()
    try:
        parsed = parser.parse(data)
        rows, skipped = normalize_rows(parsed.rows, account.currency)
    except ValueError as exc:
        raise ImportRefused("{}", exc) from exc
    _check(account, parsed, parser.key.source_format)
    statement_id = None
    if parsed.summary:
        statement = await _save_statement(session, account, source.id, parsed.summary)
        statement_id = statement.id
    counts = await insert_transactions(
        session,
        household_id=account.household_id,
        account=account,
        import_job=job,
        rows=rows,
        statement_id=statement_id,
        statement_for=await _statement_lookup(session, account),
    )
    job.rows_read = len(parsed.rows)
    job.rows_new = counts.rows_new
    job.rows_matched = counts.rows_matched
    job.rows_duplicate = counts.rows_duplicate
    job.rows_skipped = skipped
    job.status = "succeeded"
    job.finished_at = datetime.now(UTC)
    await session.flush()
    return ImportResult(
        "imported",
        job.id,
        rows_read=job.rows_read,
        rows_new=counts.rows_new,
        rows_matched=counts.rows_matched,
        rows_duplicate=counts.rows_duplicate,
        rows_skipped=skipped,
        rows_review=counts.rows_review,
    )


async def _after_failure(
    session: AsyncSession,
    store: FileStore,
    household_id: int,
    account_id: int,
    data: bytes,
    filename: str,
    parser: Parser | None,
) -> None:
    """Record the failed job, if a parser was picked, and drop the stored file.

    A job must name a source file, so the file of a failed import is recorded
    as deleted, which lets it be imported again.
    """
    sha256 = hashlib.sha256(data).hexdigest()
    if parser:
        source = await session.scalar(
            select(SourceFile).where(
                SourceFile.household_id == household_id, SourceFile.sha256 == sha256
            )
        )
        now = datetime.now(UTC)
        if source is None:
            source = SourceFile(
                household_id=household_id,
                sha256=sha256,
                original_filename=filename,
                media_type=_media_type(data, filename),
                size_bytes=len(data),
                uploaded_at=now,
                deleted_at=now,
            )
            session.add(source)
            await session.flush()
        session.add(
            ImportJob(
                household_id=household_id,
                source_file_id=source.id,
                account_id=account_id,
                parser_name=parser.name,
                parser_version=parser.version,
                source_format=parser.key.source_format,
                status="failed",
                started_at=now,
                finished_at=now,
            )
        )
    # The store is shared, so a blob any live record names stays.
    live = await session.scalar(
        select(SourceFile.id)
        .where(SourceFile.sha256 == sha256, SourceFile.deleted_at.is_(None))
        .limit(1)
    )
    if live is None and store.exists(sha256):
        store.delete(sha256)


async def import_file(
    session_factory: SessionFactory,
    store: FileStore,
    household_id: int,
    account_id: int,
    data: bytes,
    filename: str,
) -> ImportResult:
    """Import the bytes of one file into an account, in one transaction.

    A failure writes nothing to the ledger and keeps no stored file; once a
    parser has been picked it is also recorded as a `failed` job.

    Raises:
        ImportRefused: the household has no such account, there is no parser
            for the file, or the file cannot be read or is not the account's.
        StorageError: the file cannot be stored.
    """
    media_type = _media_type(data, filename)
    parser: Parser | None = None
    try:
        async with session_factory() as session, session.begin():
            repository = HouseholdRepository(session, household_id)
            account = await repository.get(Account, account_id)
            if account is None:
                raise ImportRefused("no account has id {}", account_id)
            source, outcome = await register_source_file(
                session, store, household_id, data, filename, media_type, None
            )
            if outcome == "already_imported":
                return ImportResult(outcome)
            # A file whose only imports failed was never imported.
            if outcome == "restored" and await session.scalar(
                select(ImportJob.id)
                .where(
                    ImportJob.source_file_id == source.id,
                    ImportJob.status == "succeeded",
                )
                .limit(1)
            ):
                return ImportResult(outcome)
            parser = _parser(account, media_type)
            return await _import(session, account, source, parser, data)
    except Exception:
        async with session_factory() as session, session.begin():
            await _after_failure(
                session,
                store,
                household_id,
                account_id,
                data,
                filename,
                parser,
            )
        raise
