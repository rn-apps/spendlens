"""The ledger tables of schema v1 and the rules the database enforces on them."""

import pytest
from factories import (
    add_parts,
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_tag,
    make_transaction,
    make_transfer_link,
    tag_part,
)
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import Connection, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import AllocationTag, TransactionAllocation

LEDGER_TABLES = (
    "transfer_links",
    "merchants",
    "merchant_aliases",
    "categories",
    "classification_rules",
    "classification_suggestions",
    "reconciliation_exceptions",
    "audit_events",
    "tags",
    "transaction_tags",
    "transaction_allocations",
    "allocation_tags",
)
LATER_TABLES = (
    "attachments",
    "saved_queries",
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


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_parts_must_add_up_when_committed(session: AsyncSession) -> None:
    household = await make_household(session)
    account = await make_account(session, household)
    category = await make_category(session, household.id)

    async def split_row(*amounts: int) -> tuple[int, list[int]]:
        row = await make_transaction(session, account)
        parts = await add_parts(session, row, category, *amounts)
        return row.id, [part.id for part in parts]

    valid, (first, second) = await split_row(-400, -600)
    bare, _ = await split_row()
    await session.commit()

    async def run(statement: str, **values: int) -> None:
        await session.execute(text(statement), values)

    async def refused() -> None:
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()
        # A rollback expires what the helpers read.
        await session.refresh(account)
        await session.refresh(category)

    await split_row(-400, -500)
    await refused()

    await run("DELETE FROM transaction_allocations WHERE id = :id", id=first)
    await refused()

    await run(
        "UPDATE transaction_allocations SET amount_minor = -401 WHERE id = :id",
        id=first,
    )
    await refused()

    await run(
        "UPDATE transaction_allocations SET transaction_id = :to WHERE id = :id",
        to=bare,
        id=first,
    )
    await refused()

    await run("UPDATE transactions SET amount_minor = -1100 WHERE id = :id", id=valid)
    await refused()

    await split_row(-1500, 500)
    await refused()

    # A valid change of all the parts at once, then the removal of all of them.
    for part, amount in ((first, -300), (second, -700)):
        await run(
            "UPDATE transaction_allocations SET amount_minor = :amount WHERE id = :id",
            amount=amount,
            id=part,
        )
    await session.commit()
    await run(
        "DELETE FROM transaction_allocations WHERE transaction_id = :id", id=valid
    )
    await session.commit()


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_a_part_of_zero_is_refused(session: AsyncSession) -> None:
    household = await make_household(session)
    account = await make_account(session, household)
    category = await make_category(session, household.id)
    row = await make_transaction(session, account)

    with pytest.raises(IntegrityError):
        await add_parts(session, row, category, -1000, 0)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_deleting_a_transaction_deletes_its_parts(
    session: AsyncSession,
) -> None:
    household = await make_household(session)
    account = await make_account(session, household)
    category = await make_category(session, household.id)
    row = await make_transaction(session, account)
    await add_parts(session, row, category, -400, -600)
    await session.commit()

    await session.delete(row)
    await session.commit()

    count = select(func.count()).select_from(TransactionAllocation)
    assert await session.scalar(count) == 0


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_an_allocation_has_a_tag_once(session: AsyncSession) -> None:
    household = await make_household(session)
    account = await make_account(session, household)
    category = await make_category(session, household.id)
    row = await make_transaction(session, account)
    (part,) = await add_parts(session, row, category, -1000)
    tag = await make_tag(session, household.id)
    await tag_part(session, part, tag)

    with pytest.raises(IntegrityError):
        await tag_part(session, part, tag)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_deleting_a_part_or_a_tag_deletes_the_pair(
    session: AsyncSession,
) -> None:
    household = await make_household(session)
    account = await make_account(session, household)
    category = await make_category(session, household.id)
    row = await make_transaction(session, account)
    first, second = await add_parts(session, row, category, -400, -600)
    kept, gone = [await make_tag(session, household.id) for _ in range(2)]
    await tag_part(session, first, kept)
    await tag_part(session, second, kept, gone)
    await session.commit()

    count = select(func.count()).select_from(AllocationTag)
    await session.delete(gone)
    await session.commit()
    assert await session.scalar(count) == 2
    await session.delete(row)
    await session.commit()
    assert await session.scalar(count) == 0
