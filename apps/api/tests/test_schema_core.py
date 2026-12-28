"""The core tables of schema v1 and the rules the database enforces on them."""

from datetime import date

import pytest
from factories import (
    make_account,
    make_household,
    make_import_job,
    make_raw_transaction,
    make_source_file,
    make_transaction,
)
from rn_forge.sqlalchemy import AuditMixin
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import Double, Float, Numeric, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import Base

CORE_TABLES = (
    "households",
    "people",
    "accounts",
    "source_files",
    "import_jobs",
    "statements",
    "raw_transactions",
    "transactions",
)


async def _columns(session: AsyncSession, schema: str) -> list[tuple[str, str, str]]:
    result = await session.execute(
        text(
            "SELECT table_name, column_name, data_type "
            "FROM information_schema.columns WHERE table_schema = :schema"
        ),
        {"schema": schema},
    )
    return [(row[0], row[1], row[2]) for row in result]


def test_models_use_audit_mixin() -> None:
    models = [mapper.class_ for mapper in Base.registry.mappers]
    assert models
    assert all(issubclass(model, AuditMixin) for model in models)


def test_models_define_no_float_columns() -> None:
    for table in Base.metadata.tables.values():
        for column in table.columns:
            assert not isinstance(column.type, Float | Double), column
            if isinstance(column.type, Numeric):
                assert column.name == "confidence", column


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_core_tables_exist_after_upgrade(
    session: AsyncSession, migrated: PostgresSchema
) -> None:
    present = {table for table, _, _ in await _columns(session, migrated.name)}
    assert set(CORE_TABLES) <= present


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_core_columns_match_models(
    session: AsyncSession, migrated: PostgresSchema
) -> None:
    columns = await _columns(session, migrated.name)
    for name in CORE_TABLES:
        in_database = {column for table, column, _ in columns if table == name}
        assert in_database == set(Base.metadata.tables[name].columns.keys()), name


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_amount_columns_are_bigint(
    session: AsyncSession, migrated: PostgresSchema
) -> None:
    amounts = [
        (table, column, data_type)
        for table, column, data_type in await _columns(session, migrated.name)
        if column.endswith("_minor")
    ]
    assert amounts
    assert all(data_type == "bigint" for _, _, data_type in amounts), amounts


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_raw_fingerprint_unique_per_account_and_format(
    session: AsyncSession,
) -> None:
    household = await make_household(session)
    account = await make_account(session, household)
    other = await make_account(session, household)
    job = await make_import_job(session, account)
    await make_raw_transaction(session, job, fingerprint="same")

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await make_raw_transaction(session, job, fingerprint="same")

    await make_raw_transaction(session, job, fingerprint="same", account_id=other.id)
    await make_raw_transaction(session, job, fingerprint="same", source_format="pdf")


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_transaction_has_one_raw_row_per_format(session: AsyncSession) -> None:
    household = await make_household(session)
    account = await make_account(session, household)
    job = await make_import_job(session, account)
    txn = await make_transaction(session, account)
    first = await make_raw_transaction(session, job, transaction_id=txn.id)
    await session.refresh(first)
    assert first.occurrence == 1

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await make_raw_transaction(session, job, transaction_id=txn.id)

    await make_raw_transaction(session, job, transaction_id=txn.id, source_format="pdf")


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_transactions_require_a_date(session: AsyncSession) -> None:
    household = await make_household(session)
    account = await make_account(session, household)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await make_transaction(session, account, txn_date=None, posting_date=None)

    txn = await make_transaction(session, account, txn_date=date(2026, 2, 3))
    await session.refresh(txn)
    assert txn.ledger_date == date(2026, 2, 3)

    posted = await make_transaction(session, account, posting_date=date(2026, 2, 5))
    await session.refresh(posted)
    assert posted.ledger_date == date(2026, 2, 5)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_source_files_sha256_unique_per_household(session: AsyncSession) -> None:
    first = await make_household(session)
    second = await make_household(session)
    await make_source_file(session, first.id, sha256="a" * 64)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await make_source_file(session, first.id, sha256="a" * 64)

    await make_source_file(session, second.id, sha256="a" * 64)
