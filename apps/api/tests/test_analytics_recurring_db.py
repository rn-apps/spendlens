"""Recurring series read from the ledger."""

from datetime import date

import pytest
from factories import make_account, make_household, make_merchant, make_transaction
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.recurring import recurring_series

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def test_recurring_series_reads_only_the_filter_household_and_range(
    session: AsyncSession,
):
    households = []
    for _ in range(2):
        household = await make_household(session)
        account = await make_account(session, household)
        merchant = await make_merchant(
            session, household.id, canonical_name="STREAMING"
        )
        ids = []
        for month in range(1, 6):
            row = await make_transaction(
                session,
                account,
                merchant_id=merchant.id,
                txn_date=date(2026, month, 5),
            )
            ids.append(row.id)
        # Neither a refund nor a suspected duplicate is a charge.
        for overrides in (
            {"transaction_type": "refund", "amount_minor": 1000},
            {"status": "review"},
        ):
            await make_transaction(
                session,
                account,
                merchant_id=merchant.id,
                txn_date=date(2026, 3, 6),
                **overrides,
            )
        households.append((household, merchant, ids))
    household, merchant, ids = households[0]
    criteria = MetricFilter(
        household_id=household.id,
        date_from=date(2026, 2, 1),
        date_to=date(2026, 4, 30),
    )

    [series] = await recurring_series(session, criteria, as_of=date(2026, 4, 30))

    assert (series.merchant_id, series.merchant_name) == (merchant.id, "STREAMING")
    assert series.charge_ids == tuple(ids[1:4])
    assert series.active
