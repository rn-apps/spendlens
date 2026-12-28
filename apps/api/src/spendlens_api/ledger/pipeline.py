"""The steps that run over a household's ledger after rows arrive."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spendlens_api.db.models import Account
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ingest.pipeline import ImportResult, import_file
from spendlens_api.ingest.storage import FileStore
from spendlens_api.ledger.classify import ClassifyResult, classify_household
from spendlens_api.ledger.merchants import assign_merchants
from spendlens_api.ledger.reconcile import (
    UnknownAccount,
    open_exceptions,
    reconcile_household,
)
from spendlens_api.ledger.transfers import run_matching

__all__ = ["ProcessResult", "import_and_process", "process_household"]


@dataclass(frozen=True)
class ProcessResult:
    """The transfers newly linked, the open exceptions and the classification."""

    linked_transfers: int
    open_exceptions: int
    classified: ClassifyResult


async def process_household(session: AsyncSession, household_id: int) -> ProcessResult:
    """Reconcile, match, assign merchants, then classify.

    The caller's transaction commits.
    """
    await reconcile_household(session, household_id)
    linked = await run_matching(session, household_id)
    await assign_merchants(session, household_id)
    classified = await classify_household(session, household_id)
    return ProcessResult(
        len(linked), len(await open_exceptions(session, household_id)), classified
    )


async def import_and_process(
    sessions: async_sessionmaker[AsyncSession],
    store: FileStore,
    household_id: int,
    account_id: int,
    data: bytes,
    filename: str,
) -> tuple[ImportResult, ProcessResult]:
    """Import one file into an account, then process the household.

    The import and the processing are separate transactions, so a file that was
    imported stays imported; uploading it again processes the household again.

    Raises:
        UnknownAccount: the household has no such account.
        ImportRefused: the file cannot be imported into the account.
        StorageError: the file cannot be stored.
    """
    async with sessions() as session:
        repository = HouseholdRepository(session, household_id)
        if await repository.get(Account, account_id) is None:
            raise UnknownAccount("no account has id {}", account_id)
    result = await import_file(
        sessions, store, household_id, account_id, data, filename
    )
    async with sessions() as session, session.begin():
        processed = await process_household(session, household_id)
    return result, processed
