"""Uploading a file and listing what has been imported."""

from __future__ import annotations

from datetime import datetime
from pathlib import PurePath
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from rn_forge.fastapi import page_params
from rn_forge.web import ContentTooLarge, Cursor, Page
from rn_forge.web.models import WireModel

from spendlens_api.config import Settings
from spendlens_api.http.dependencies import (
    CurrentHousehold,
    Id,
    Session,
    Sessions,
    get_settings,
)
from spendlens_api.ingest.storage import FileStore
from spendlens_api.ledger import queries
from spendlens_api.ledger.pipeline import import_and_process

__all__ = ["MAX_FILE_BYTES", "router"]

MAX_FILE_BYTES = 20 * 1024 * 1024

router = APIRouter(prefix="/v1", tags=["imports"])

PAGE = page_params(cap=200, default=50)


class Classified(WireModel):
    """How the household's classifiable rows got their category."""

    manual: int
    rule: int
    merchant: int
    suggestion: int
    unclassified: int
    changed: int


class Processing(WireModel):
    """What processing the household did after the import."""

    linked_transfers: int
    open_exceptions: int
    classified: Classified


class ImportOutcome(WireModel):
    """What one upload did. Only an ``imported`` outcome has a job and counts."""

    outcome: Literal["imported", "already_imported", "restored"]
    import_job_id: int | None
    rows_read: int
    rows_new: int
    rows_matched: int
    rows_duplicate: int
    rows_skipped: int
    rows_review: int
    processing: Processing


class ImportJob(WireModel):
    """One run of a parser over a file."""

    id: int
    file_name: str
    account_id: int
    account_name: str
    source_format: str
    status: str
    rows_read: int
    rows_new: int
    rows_matched: int
    rows_duplicate: int
    rows_skipped: int
    started_at: datetime
    finished_at: datetime | None


@router.post("/imports", operation_id="createImport")
async def create_import(
    file: Annotated[UploadFile, File()],
    account_id: Annotated[Id, Form(alias="accountId")],
    household: CurrentHousehold,
    sessions: Sessions,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ImportOutcome:
    """Import one file into an account, then process the household."""
    if file.size is not None and file.size > MAX_FILE_BYTES:
        raise ContentTooLarge("the file is over 20 MB")
    result, processed = await import_and_process(
        sessions,
        FileStore(settings.storage_dir, settings.key_file),
        household.id,
        account_id,
        await file.read(),
        PurePath(file.filename or "upload").name,
    )
    return ImportOutcome(
        outcome=result.outcome,
        import_job_id=result.import_job_id,
        rows_read=result.rows_read,
        rows_new=result.rows_new,
        rows_matched=result.rows_matched,
        rows_duplicate=result.rows_duplicate,
        rows_skipped=result.rows_skipped,
        rows_review=result.rows_review,
        processing=Processing(
            linked_transfers=processed.linked_transfers,
            open_exceptions=processed.open_exceptions,
            classified=Classified.model_validate(processed.classified),
        ),
    )


@router.get("/imports", operation_id="listImports")
async def list_imports(
    household: CurrentHousehold,
    session: Session,
    page: Annotated[tuple[int, Cursor | None], Depends(PAGE)],
) -> Page[ImportJob]:
    """List the import jobs, newest first."""
    size, cursor = page
    found = await queries.import_jobs(session, household.id, size, cursor)
    return Page[ImportJob](
        items=[ImportJob.model_validate(row) for row in found.items],
        next_page_token=found.next_page_token,
    )
