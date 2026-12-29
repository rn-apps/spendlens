"""Savings opportunities on split transactions."""

from datetime import date

import pytest
from factories import (
    add_parts,
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_transaction,
)
from savings_data import make_subscribed
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.savings import (
    Opportunity,
    detect_savings,
    ranked_opportunities,
)
from spendlens_api.db.models import Transaction

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def _detect(
    session: AsyncSession, filter: MetricFilter, targets: dict[int, int] | None = None
) -> list[Opportunity]:
    await detect_savings(session, filter, targets or {})
    ranked, _ = await ranked_opportunities(session, filter.household_id)
    return ranked


async def test_creep_and_overspend_count_the_parts(session):
    household = await make_household(session)
    account = await make_account(session, household)
    food = await make_category(session, household.id, name="Food")
    own = await make_category(session, household.id, name="Own")
    rows: list[Transaction] = []
    for month, spent in enumerate((1000, 1000, 1000, 9000, 9000, 9000), start=1):
        row = await make_transaction(
            session,
            account,
            txn_date=date(2026, month, 10),
            amount_minor=-spent,
            category_id=own.id,
        )
        await add_parts(session, row, food, -(spent - 500), -500)
        rows.append(row)
    filter = MetricFilter(
        household.id, date_from=date(2026, 1, 1), date_to=date(2026, 6, 30)
    )

    found = await _detect(session, filter, {food.id: 1000, own.id: 1000})

    recent = tuple(row.id for row in rows[3:])
    assert {(each.type, each.key): each.evidence_transaction_ids for each in found} == {
        ("creep", f"category:{food.id}:3m"): recent,
        ("discretionary_overspend", f"category:{food.id}"): recent,
    }


async def test_a_split_fee_counts_once_as_evidence(session):
    household = await make_household(session)
    account = await make_account(session, household)
    food = await make_category(session, household.id)
    fee = await make_transaction(
        session, account, transaction_type="fee", amount_minor=-900
    )
    await add_parts(session, fee, food, -600, -300)
    filter = MetricFilter(
        household.id, date_from=date(2026, 1, 1), date_to=date(2026, 1, 31)
    )

    (charged,) = await _detect(session, filter)

    assert charged.type == "interest_and_fees"
    assert charged.evidence_transaction_ids == (fee.id,)
    assert charged.est_annual_effect_minor == 900 * 365 // 31


async def test_a_split_charge_takes_the_category_of_its_largest_part(session):
    household = await make_household(session)
    account = await make_account(session, household)
    utilities = await make_category(session, household.id, slug="utilities")
    fun = await make_category(session, household.id, slug="fun")
    merchant = await make_merchant(session, household.id)
    for month in range(1, 7):
        row = await make_transaction(
            session,
            account,
            txn_date=date(2026, month, 5),
            amount_minor=-1000,
            merchant_id=merchant.id,
            category_id=fun.id,
        )
        # The largest part is a bill; the last one is not.
        await add_parts(session, row, utilities, -700)
        await add_parts(session, row, fun, -300)
    filter = MetricFilter(household.id, date_to=date(2026, 6, 30))

    found = await _detect(session, filter)

    assert [each.type for each in found if each.type == "unused_subscription"] == []


async def test_a_split_does_not_change_a_subscription(session):
    data = await make_subscribed(session)
    food = await make_category(session, data.household.id)
    before = {
        (each.type, each.est_annual_effect_minor, each.evidence_transaction_ids)
        for each in await _detect(session, data.filter)
    }

    for charge_id in data.charge_ids:
        row = await session.get_one(Transaction, charge_id)
        await add_parts(session, row, food, row.amount_minor + 100, -100)
    after = {
        (each.type, each.est_annual_effect_minor, each.evidence_transaction_ids)
        for each in await _detect(session, data.filter)
    }

    assert after == before
