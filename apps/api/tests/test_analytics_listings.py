"""Spikes read from the ledger, and the refund, fee and cash advance listings."""

from dataclasses import replace
from datetime import date

import pytest
from factories import (
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_transaction,
)
from golden import load_golden
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.anomalies import (
    CashAdvance,
    ChargeTotal,
    RefundSummary,
    cash_advances,
    fees_and_interest,
    refund_summary,
    spikes,
)
from spendlens_api.analytics.filters import MetricFilter

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def _account(session: AsyncSession, **overrides):
    household = await make_household(session)
    account = await make_account(session, household, **overrides)
    return MetricFilter(household_id=household.id), account


async def _add(session, account, kind, amount, on, **overrides) -> int:
    row = await make_transaction(
        session,
        account,
        transaction_type=kind,
        amount_minor=amount,
        txn_date=on,
        **overrides,
    )
    return row.id


async def test_spike_carries_ids_of_the_months_transactions(session):
    criteria, account = await _account(session)
    category = await make_category(session, criteria.household_id)
    values = {"category_id": category.id}
    for month in range(1, 7):
        await _add(session, account, "purchase", -1000, date(2026, month, 3), **values)
    ids = [
        await _add(session, account, kind, amount, date(2026, 7, day), **values)
        for kind, amount, day in [("purchase", -20000, 3), ("refund", 500, 9)]
    ]
    await _add(session, account, "purchase", -100, date(2026, 7, 4))

    [spike] = await spikes(session, replace(criteria, date_from=date(2026, 7, 8)))

    assert (spike.category_id, spike.month) == (category.id, date(2026, 7, 1))
    assert (spike.current_minor, spike.baseline_minor) == (19500, 1000)
    assert spike.transaction_ids == tuple(ids)
    assert await spikes(session, replace(criteria, date_to=date(2026, 6, 30))) == []


async def test_refund_summary_groups_by_merchant_with_count(session):
    criteria, account = await _account(session)
    shop = await make_merchant(session, criteria.household_id, canonical_name="SHOP")
    day = date(2026, 1, 5)
    ids = [
        await _add(session, account, "refund", amount, day, merchant_id=shop.id)
        for amount in (100, 200)
    ]
    unnamed = await _add(session, account, "refund", 50, day)
    await _add(session, account, "purchase", -900, day, merchant_id=shop.id)

    assert await refund_summary(session, criteria) == [
        RefundSummary(shop.id, "SHOP", 300, 2, tuple(ids)),
        RefundSummary(None, None, 50, 1, (unnamed,)),
    ]


async def test_fees_and_interest_totals_by_account_and_month(session):
    criteria, account = await _account(session, display_name="Card")
    jan, feb = date(2026, 1, 1), date(2026, 2, 1)
    first = await _add(session, account, "fee", -100, jan)
    second = await _add(session, account, "fee", -200, feb)
    third = await _add(session, account, "interest", -7, feb)

    result = await fees_and_interest(session, criteria)

    assert (result.fee_minor, result.interest_minor) == (300, 7)
    assert result.by_account == (
        ChargeTotal("fee", account.id, "Card", 300, (first, second)),
        ChargeTotal("interest", account.id, "Card", 7, (third,)),
    )
    assert result.by_month == (
        ChargeTotal("fee", jan, "2026-01", 100, (first,)),
        ChargeTotal("fee", feb, "2026-02", 200, (second,)),
        ChargeTotal("interest", feb, "2026-02", 7, (third,)),
    )
    assert result.transaction_ids == (first, second, third)
    only_interest = replace(criteria, transaction_types=frozenset({"interest"}))
    assert (await fees_and_interest(session, only_interest)).fee_minor == 0


async def test_cash_advances_lists_each_row_and_total(session):
    criteria, account = await _account(session, display_name="Card")
    later = await _add(session, account, "cash_advance", -300, date(2026, 2, 1))
    earlier = await _add(session, account, "cash_advance", -200, date(2026, 1, 1))

    result = await cash_advances(session, criteria)

    assert result.items == (
        CashAdvance(earlier, date(2026, 1, 1), account.id, "Card", None, 200),
        CashAdvance(later, date(2026, 2, 1), account.id, "Card", None, 300),
    )
    assert result.total_minor == 500
    assert result.transaction_ids == (earlier, later)
    only_fees = replace(criteria, transaction_types=frozenset({"fee"}))
    assert (await cash_advances(session, only_fees)).total_minor == 0


async def test_listings_exclude_other_household(session):
    criteria, _ = await _account(session)
    _, account = await _account(session)
    for month in range(1, 7):
        await _add(session, account, "purchase", -100, date(2026, month, 3))
    for kind, amount in [
        ("purchase", -90000),
        ("refund", 100),
        ("fee", -100),
        ("interest", -100),
        ("cash_advance", -100),
    ]:
        await _add(session, account, kind, amount, date(2026, 7, 3))

    assert await spikes(session, criteria) == []
    assert await refund_summary(session, criteria) == []
    assert (await fees_and_interest(session, criteria)).transaction_ids == ()
    assert (await cash_advances(session, criteria)).transaction_ids == ()


async def test_golden_dataset_fee_interest_cash_totals_match_metrics(session):
    household = (await load_golden(session))[0]
    criteria = MetricFilter(household_id=household.id)

    charges = await fees_and_interest(session, criteria)
    advances = await cash_advances(session, criteria)

    assert (charges.interest_minor, charges.fee_minor) == (800, 800)
    assert advances.total_minor == 2000
