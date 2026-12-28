"""Writing detected opportunities."""

from datetime import date

import pytest
from factories import make_category, make_merchant, make_transaction
from rn_forge.sqlalchemy.testing import PostgresSchema
from savings_data import make_subscribed
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.savings import (
    detect_savings,
    ranked_opportunities,
    set_status,
)
from spendlens_api.db.models import SavingsOpportunity

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def _rows(session: AsyncSession) -> list[SavingsOpportunity]:
    statement = select(SavingsOpportunity).order_by(SavingsOpportunity.id)
    found = await session.scalars(statement.execution_options(populate_existing=True))
    return list(found)


async def test_migration_creates_savings_opportunities_table(
    session: AsyncSession, migrated: PostgresSchema
):
    found = await session.scalar(
        text(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema = :schema AND table_name = 'savings_opportunities'"
        ),
        {"schema": migrated.name},
    )
    assert found == 1


async def test_detect_twice_creates_one_row_per_key(session: AsyncSession):
    data = await make_subscribed(session)
    await detect_savings(session, data.filter, {})
    first = [(r.type, r.key) for r in await _rows(session)]
    await detect_savings(session, data.filter, {})

    assert [(r.type, r.key) for r in await _rows(session)] == first
    assert len(first) == len(set(first))
    assert {kind for kind, _ in first} == {
        "unused_subscription",
        "interest_and_fees",
        "price_increase",
    }
    assert all("STREAMCO" in r.title for r in await _rows(session) if "merch" in r.key)


async def test_redetect_keeps_status_and_note(session: AsyncSession):
    data = await make_subscribed(session)
    await detect_savings(session, data.filter, {})
    target = (await _rows(session))[0]
    await set_status(session, data.household.id, target.id, "accepted", "will do")
    await make_transaction(
        session, data.account, transaction_type="fee", amount_minor=-300
    )

    await detect_savings(session, data.filter, {})

    kept = {r.id: r for r in await _rows(session)}[target.id]
    assert (kept.status, kept.status_note) == ("accepted", "will do")


async def test_rejected_opportunity_is_not_proposed_again(session: AsyncSession):
    data = await make_subscribed(session)
    await detect_savings(session, data.filter, {})
    for row in await _rows(session):
        await set_status(session, data.household.id, row.id, "rejected", "no")

    await detect_savings(session, data.filter, {})

    assert {r.status for r in await _rows(session)} == {"rejected"}


async def test_redetect_removes_only_proposed_rows_no_longer_detected(
    session: AsyncSession,
):
    data = await make_subscribed(session)
    await detect_savings(session, data.filter, {})
    by_type = {r.type: r.id for r in await _rows(session)}
    await set_status(
        session, data.household.id, by_type["price_increase"], "accepted", None
    )
    empty = data.filter.__class__(
        household_id=data.household.id,
        date_from=data.filter.date_from.replace(year=2020),
        date_to=data.filter.date_to.replace(year=2020),
    )

    await detect_savings(session, empty, {})

    assert [r.id for r in await _rows(session)] == [by_type["price_increase"]]


async def test_savings_rows_are_household_scoped(session: AsyncSession):
    mine = await make_subscribed(session)
    theirs = await make_subscribed(session, name="Other")
    await detect_savings(session, mine.filter, {})
    await detect_savings(session, theirs.filter, {})

    found, _ = await ranked_opportunities(session, mine.household.id)
    evidence = {i for o in found for i in o.evidence_transaction_ids}

    assert set(mine.charge_ids) <= evidence
    assert evidence.isdisjoint(theirs.charge_ids)
    assert {r.household_id for r in await _rows(session)} == {
        mine.household.id,
        theirs.household.id,
    }


@pytest.mark.parametrize(("slug", "expected"), [("utilities", 0), ("media", 1)])
async def test_two_bills_of_one_category_are_not_duplicates(
    session: AsyncSession, slug: str, expected: int
):
    data = await make_subscribed(session)
    top = await make_category(session, data.household.id, slug=slug)
    category = await make_category(session, data.household.id, parent_id=top.id)
    for _ in range(2):
        merchant = await make_merchant(session, data.household.id)
        for month in range(1, 6):
            await make_transaction(
                session,
                data.account,
                txn_date=date(2026, month, 5),
                posting_date=date(2026, month, 6),
                merchant_id=merchant.id,
                category_id=category.id,
            )

    await detect_savings(session, data.filter, {})

    kinds = [r.type for r in await _rows(session)]
    assert kinds.count("duplicated_service") == expected
