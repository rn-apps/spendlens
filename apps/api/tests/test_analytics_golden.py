"""The golden dataset pins the totals of the metric definitions."""

from dataclasses import replace
from datetime import date

import pytest
import pytest_asyncio
from golden import GoldenHousehold, load_golden, read_golden
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.metrics import breakdown, gross_spend, summary

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

EXPECTED = read_golden("expected")


@pytest_asyncio.fixture
async def households(session: AsyncSession) -> list[GoldenHousehold]:
    return await load_golden(session)


@pytest.fixture
def period(households: list[GoldenHousehold]) -> MetricFilter:
    bounds = read_golden("ledger")["period"]
    return MetricFilter(
        household_id=households[0].id,
        date_from=date.fromisoformat(bounds["from"]),
        date_to=date.fromisoformat(bounds["to"]),
    )


async def _by_label(session, criteria, dimension, measure) -> dict[str, int]:
    rows = await breakdown(session, criteria, dimension, measure)
    return {row.label: row.amount_minor for row in rows}


async def _totals(session, criteria) -> dict[str, int]:
    result = await summary(session, criteria)
    return {
        "gross": result.gross_spend_minor,
        "refunds": result.refunds_minor,
        "net": result.net_spend_minor,
        "income": result.income_minor,
        "non_spend": result.non_spend_activity_minor,
        "financing_cost": result.financing_cost_minor,
    }


async def test_golden_period_totals(session, period):
    assert await _totals(session, period) == EXPECTED["period_totals"]


async def test_golden_monthly_gross_posting_basis(session, period):
    actual = await _by_label(session, period, "month", "gross")
    assert actual == EXPECTED["monthly_gross_posting"]


async def test_golden_monthly_gross_transaction_basis(session, period):
    criteria = replace(period, date_basis="transaction")
    actual = await _by_label(session, criteria, "month", "gross")
    assert actual == EXPECTED["monthly_gross_transaction"]


async def test_golden_gross_by_category(session, period):
    actual = await _by_label(session, period, "category", "gross")
    assert actual == EXPECTED["gross_by_category"]


async def test_golden_net_by_category(session, period):
    actual = await _by_label(session, period, "category", "net")
    assert actual == EXPECTED["net_by_category"]


async def test_golden_gross_and_net_by_person(session, period):
    gross = await _by_label(session, period, "person", "gross")
    net = await _by_label(session, period, "person", "net")
    assert gross == EXPECTED["gross_by_person"]
    assert net == EXPECTED["net_by_person"]


async def test_golden_gross_by_account(session, period, households):
    rows = await _by_label(session, period, "account", "gross")
    # An account with no outflow has no row.
    actual = {name: rows.get(name, 0) for name in households[0].accounts}
    assert actual == EXPECTED["gross_by_account"]


async def test_golden_filtered_card_one_january(session, period, households):
    criteria = replace(
        period,
        date_to=date(2026, 1, 31),
        account_ids=frozenset({households[0].accounts["card 1"]}),
    )
    assert await gross_spend(session, criteria) == EXPECTED["filtered_card_one_january"]


async def test_golden_other_household_row_changes_nothing(session, period, households):
    other = replace(period, household_id=households[1].id)
    assert await gross_spend(session, other) == 99999
    assert await _totals(session, period) == EXPECTED["period_totals"]
