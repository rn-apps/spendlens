"""Rows with sensible defaults. Each helper flushes, so the row has its id."""

from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import count
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    AllocationTag,
    Base,
    Category,
    Household,
    ImportJob,
    Merchant,
    Person,
    RawTransaction,
    SourceFile,
    Statement,
    Tag,
    Transaction,
    TransactionAllocation,
    TransactionTag,
    TransferLink,
)

_sequence = count(1)


async def _save[M: Base](session: AsyncSession, row: M) -> M:
    session.add(row)
    await session.flush()
    return row


async def make_household(session: AsyncSession, **overrides: Any) -> Household:
    values: dict[str, Any] = {"name": "Test Household", "home_currency": "USD"}
    return await _save(session, Household(**(values | overrides)))


async def make_person(
    session: AsyncSession, household: Household, **overrides: Any
) -> Person:
    values: dict[str, Any] = {
        "household_id": household.id,
        "display_name": f"Person {next(_sequence)}",
    }
    return await _save(session, Person(**(values | overrides)))


async def make_account(
    session: AsyncSession,
    household: Household,
    owner: Person | None = None,
    **overrides: Any,
) -> Account:
    owner = owner or await make_person(session, household)
    values: dict[str, Any] = {
        "household_id": household.id,
        "institution": "Example Bank",
        "account_type": "credit_card",
        "last4": "0000",
        "owner_person_id": owner.id,
        "currency": "USD",
        "display_name": f"Account {next(_sequence)}",
        "adapter_name": "example",
    }
    return await _save(session, Account(**(values | overrides)))


async def make_source_file(
    session: AsyncSession, household_id: int, **overrides: Any
) -> SourceFile:
    values: dict[str, Any] = {
        "household_id": household_id,
        "sha256": f"{next(_sequence):064x}",
        "original_filename": "example.csv",
        "media_type": "text/csv",
        "size_bytes": 1,
        "uploaded_at": datetime.now(UTC),
    }
    return await _save(session, SourceFile(**(values | overrides)))


async def make_import_job(
    session: AsyncSession, account: Account, **overrides: Any
) -> ImportJob:
    values: dict[str, Any] = {
        "household_id": account.household_id,
        "account_id": account.id,
        "parser_name": "example-card-csv",
        "parser_version": "1",
        "source_format": "csv",
        "status": "succeeded",
        "started_at": datetime.now(UTC),
    }
    values |= overrides
    if "source_file_id" not in values:
        source = await make_source_file(session, account.household_id)
        values["source_file_id"] = source.id
    return await _save(session, ImportJob(**values))


async def make_transaction(
    session: AsyncSession, account: Account, **overrides: Any
) -> Transaction:
    values: dict[str, Any] = {
        "household_id": account.household_id,
        "account_id": account.id,
        "txn_date": date(2026, 1, 15),
        "amount_minor": -1000,
        "currency": account.currency,
        "transaction_type": "purchase",
        "description": "EXAMPLE STORE",
        "status": "posted",
    }
    return await _save(session, Transaction(**(values | overrides)))


async def make_raw_transaction(
    session: AsyncSession, job: ImportJob, **overrides: Any
) -> RawTransaction:
    number = next(_sequence)
    values: dict[str, Any] = {
        "household_id": job.household_id,
        "import_job_id": job.id,
        "account_id": job.account_id,
        "source_format": job.source_format,
        "row_ref": str(number),
        "fingerprint": f"fingerprint-{number}",
    }
    return await _save(session, RawTransaction(**(values | overrides)))


async def make_statement(
    session: AsyncSession, account: Account, **overrides: Any
) -> Statement:
    values: dict[str, Any] = {
        "household_id": account.household_id,
        "account_id": account.id,
        "period_start": date(2026, 1, 1),
        "period_end": date(2026, 1, 31),
    }
    values |= overrides
    if "source_file_id" not in values:
        source = await make_source_file(session, account.household_id)
        values["source_file_id"] = source.id
    return await _save(session, Statement(**values))


async def make_category(
    session: AsyncSession, household_id: int, **overrides: Any
) -> Category:
    number = next(_sequence)
    values: dict[str, Any] = {
        "household_id": household_id,
        "slug": f"category-{number}",
        "name": f"Category {number}",
        "kind": "discretionary",
    }
    return await _save(session, Category(**(values | overrides)))


async def make_merchant(
    session: AsyncSession, household_id: int, **overrides: Any
) -> Merchant:
    values: dict[str, Any] = {
        "household_id": household_id,
        "canonical_name": f"MERCHANT {next(_sequence)}",
    }
    return await _save(session, Merchant(**(values | overrides)))


async def make_transfer_link(
    session: AsyncSession,
    outflow: Transaction,
    inflow: Transaction,
    **overrides: Any,
) -> TransferLink:
    values: dict[str, Any] = {
        "household_id": outflow.household_id,
        "outflow_txn_id": outflow.id,
        "inflow_txn_id": inflow.id,
        "match_method": "manual",
        "confidence": Decimal("1.000"),
    }
    return await _save(session, TransferLink(**(values | overrides)))


async def make_tag(session: AsyncSession, household_id: int, **overrides: Any) -> Tag:
    number = next(_sequence)
    values: dict[str, Any] = {
        "household_id": household_id,
        "name": f"Tag {number}",
        "slug": f"tag-{number}",
    }
    return await _save(session, Tag(**(values | overrides)))


async def tag_transaction(session: AsyncSession, row: Transaction, *tags: Tag) -> None:
    for tag in tags:
        await _save(
            session,
            TransactionTag(
                household_id=row.household_id, transaction_id=row.id, tag_id=tag.id
            ),
        )


async def add_parts(
    session: AsyncSession,
    row: Transaction,
    category: Category,
    *amounts: int,
    person: Person | None = None,
) -> list[TransactionAllocation]:
    """Add to *row* one part of *category* for *person* per amount, in one flush."""
    parts = [
        TransactionAllocation(
            household_id=row.household_id,
            transaction_id=row.id,
            amount_minor=amount,
            category_id=category.id,
            person_id=None if person is None else person.id,
            category_source="manual",
            allocation_source="manual",
        )
        for amount in amounts
    ]
    session.add_all(parts)
    await session.flush()
    return parts


async def tag_part(
    session: AsyncSession, part: TransactionAllocation, *tags: Tag
) -> None:
    for tag in tags:
        await _save(
            session,
            AllocationTag(
                household_id=part.household_id, allocation_id=part.id, tag_id=tag.id
            ),
        )
