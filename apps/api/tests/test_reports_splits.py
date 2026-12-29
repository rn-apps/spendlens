"""The household report on split transactions."""

from datetime import date

import pytest
from factories import (
    add_parts,
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_person,
    make_transaction,
)
from golden import load_golden
from report_checks import drilldown, rows
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.metrics import summary
from spendlens_api.db.models import Category, Household, Transaction
from spendlens_api.money import format_minor
from spendlens_api.reports.household import build_household_report
from spendlens_api.reports.model import Report

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]
GENERATED = date(2026, 3, 1)


def _period(household_id: int) -> MetricFilter:
    return MetricFilter(
        household_id=household_id,
        date_from=date(2026, 1, 1),
        date_to=date(2026, 2, 28),
    )


def _total(report: Report, key: str | None) -> int:
    return sum(t.amount_minor for t in drilldown(report, key).rows)


async def _split_golden(session: AsyncSession, household_id: int) -> None:
    """Split a purchase, a refund and a fee over categories and people."""
    member = await make_person(
        session, await session.get_one(Household, household_id), display_name="Sam"
    )
    categories = list(
        await session.scalars(
            select(Category)
            .where(Category.household_id == household_id)
            .order_by(Category.id)
        )
    )
    own = await make_category(session, household_id, name="Own")
    for kind in ("purchase", "refund", "fee"):
        row = (
            await session.scalars(
                select(Transaction)
                .where(
                    Transaction.household_id == household_id,
                    Transaction.transaction_type == kind,
                )
                .order_by(Transaction.id)
                .limit(1)
            )
        ).one()
        row.category_id = own.id
        third = int(row.amount_minor / 3)
        await add_parts(session, row, categories[0], third, person=member)
        await add_parts(session, row, categories[1], third)
        await add_parts(session, row, categories[2], row.amount_minor - 2 * third)


async def test_every_list_adds_up_to_its_figure_with_splits(session):
    (household,) = await load_golden(session, only=1)
    await _split_golden(session, household.id)
    period = _period(household.id)

    report = await build_household_report(session, period, GENERATED)

    totals = await summary(session, period)
    figures = {
        row.cells[0]: _total(report, row.drilldown) for row in rows(report, "Summary")
    }
    assert figures == {
        "Gross spend": -totals.gross_spend_minor,
        "Net spend": -totals.net_spend_minor,
        "Refunds": totals.refunds_minor,
        "Financing cost": -totals.financing_cost_minor,
        "Income": totals.income_minor,
        "Non-spend activity": -totals.non_spend_activity_minor,
    }
    for title, column, table in (
        ("Category mix", 2, 0),
        ("Top merchants", 2, 0),
        ("Monthly timeline", 3, 0),
        ("Fees, interest and cash advances", 1, 0),
        ("Fees, interest and cash advances", 2, 1),
        ("Fees, interest and cash advances", 2, 2),
    ):
        found = rows(report, title, table)
        assert found, title
        for row in found:
            # Charges are shown as money out, spend figures likewise.
            assert (
                format_minor(-_total(report, row.drilldown), "USD")
                == (row.cells[column])
            ), (title, row.cells)


async def test_a_drilldown_shows_a_split_transaction_once(session):
    household = await make_household(session)
    account = await make_account(session, household)
    merchant = await make_merchant(session, household.id)
    food = await make_category(session, household.id, name="Food")
    gifts = await make_category(session, household.id, name="Gifts")
    bought = await make_transaction(
        session, account, amount_minor=-1000, merchant_id=merchant.id
    )
    await add_parts(session, bought, food, -600, -100)
    await add_parts(session, bought, gifts, -300)

    report = await build_household_report(session, _period(household.id), GENERATED)

    def amounts(key: str) -> list[int]:
        return [row.amount_minor for row in drilldown(report, key).rows]

    assert amounts(f"category-{food.id}") == [-700]
    assert amounts(f"category-{gifts.id}") == [-300]
    assert amounts(f"merchant-{merchant.id}") == [-1000]
    assert amounts("summary-gross") == [-1000]


async def test_the_list_behind_a_spike_adds_up_to_it(session):
    household = await make_household(session)
    account = await make_account(session, household)
    food = await make_category(session, household.id, name="Food")
    gifts = await make_category(session, household.id, name="Gifts")
    for month in range(1, 5):
        await make_transaction(
            session,
            account,
            txn_date=date(2026, month, 10),
            amount_minor=-1000,
            category_id=food.id,
        )
    bought = await make_transaction(
        session, account, txn_date=date(2026, 5, 10), amount_minor=-16000
    )
    await add_parts(session, bought, food, -10000, -5000)
    await add_parts(session, bought, gifts, -1000)
    period = MetricFilter(
        household.id, date_from=date(2026, 5, 1), date_to=date(2026, 5, 31)
    )

    report = await build_household_report(session, period, GENERATED)

    (spike,) = rows(report, "Spikes")
    assert spike.cells[2] == "150.00"
    assert _total(report, spike.drilldown) == -15000


async def test_recurring_charges_show_the_whole_amount(session):
    household = await make_household(session)
    account = await make_account(session, household)
    food = await make_category(session, household.id)
    gifts = await make_category(session, household.id)
    merchant = await make_merchant(session, household.id)
    for month in (1, 2, 3):
        row = await make_transaction(
            session,
            account,
            txn_date=date(2026, month, 5),
            amount_minor=-1000,
            merchant_id=merchant.id,
        )
        await add_parts(session, row, food, -700)
        await add_parts(session, row, gifts, -300)
    period = MetricFilter(
        household.id, date_from=date(2026, 1, 1), date_to=date(2026, 3, 31)
    )

    report = await build_household_report(session, period, GENERATED)

    (series,) = rows(report, "Recurring charges")
    assert [t.amount_minor for t in drilldown(report, series.drilldown).rows] == [
        -1000,
        -1000,
        -1000,
    ]
