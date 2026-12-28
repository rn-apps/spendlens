"""The ledger tables of schema v1 and the rules the database enforces on them."""

import pytest
from factories import (
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_transaction,
    make_transfer_link,
)
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import Connection, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

LEDGER_TABLES = (
    "transfer_links",
    "merchants",
    "merchant_aliases",
    "categories",
    "classification_rules",
    "classification_suggestions",
    "reconciliation_exceptions",
    "audit_events",
)
LATER_TABLES = (
    "transaction_allocations",
    "tags",
    "transaction_tags",
    "attachments",
    "saved_queries",
    "savings_opportunities",
    "users",
)


async def _tables(session: AsyncSession, schema: str) -> set[str]:
    result = await session.scalars(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = :schema"
        ),
        {"schema": schema},
    )
    return set(result)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_ledger_tables_exist_after_upgrade(
    session: AsyncSession, migrated: PostgresSchema
) -> None:
    assert set(LEDGER_TABLES) <= await _tables(session, migrated.name)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_later_phase_tables_absent_after_upgrade(
    session: AsyncSession, migrated: PostgresSchema
) -> None:
    present = await _tables(session, migrated.name)
    assert present.isdisjoint(LATER_TABLES)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_categories_reject_third_level(session: AsyncSession) -> None:
    household = (await make_household(session)).id
    top = await make_category(session, household)
    child = await make_category(session, household, parent_id=top.id)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await make_category(session, household, parent_id=child.id)

    other = await make_category(session, household)
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(
                text("UPDATE categories SET parent_id = :parent WHERE id = :id"),
                {"parent": other.id, "id": top.id},
            )

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(
                text("UPDATE categories SET parent_id = id WHERE id = :id"),
                {"id": other.id},
            )


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_merchants_reject_third_level(session: AsyncSession) -> None:
    household = (await make_household(session)).id
    top = await make_merchant(session, household)
    child = await make_merchant(session, household, parent_merchant_id=top.id)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await make_merchant(session, household, parent_merchant_id=child.id)

    other = await make_merchant(session, household)
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(
                text(
                    "UPDATE merchants SET parent_merchant_id = :parent WHERE id = :id"
                ),
                {"parent": other.id, "id": top.id},
            )


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_transactions_merchant_id_references_merchants(
    migrated: PostgresSchema,
) -> None:
    def read(connection: Connection) -> tuple[bool, set[tuple[str, str]]]:
        inspector = inspect(connection)
        columns = {
            column["name"]: column
            for column in inspector.get_columns("transactions", schema=migrated.name)
        }
        keys = {
            (key["constrained_columns"][0], key["referred_table"])
            for key in inspector.get_foreign_keys("transactions", schema=migrated.name)
        }
        return columns["merchant_id"]["nullable"], keys

    async with migrated.engine.connect() as connection:
        nullable, keys = await connection.run_sync(read)

    assert nullable
    assert ("merchant_id", "merchants") in keys
    assert ("category_id", "categories") in keys


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_transfer_links_reject_reused_transaction(
    session: AsyncSession,
) -> None:
    household = await make_household(session)
    account = await make_account(session, household)
    a, b, c, d = [await make_transaction(session, account) for _ in range(4)]
    await make_transfer_link(session, a, b)

    for outflow, inflow in ((a, c), (c, b), (b, c), (c, a)):
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                await make_transfer_link(session, outflow, inflow)

    await make_transfer_link(session, c, d)
