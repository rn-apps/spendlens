"""Metrics, breakdowns and trends over the ledger."""

from datetime import date
from typing import Any

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_person,
    make_transaction,
)
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.metrics import (
    Row,
    TrendRow,
    breakdown,
    financing_cost,
    gross_spend,
    income,
    net_spend,
    non_spend_activity,
    refunds,
    summary,
    trend,
)
from spendlens_api.db.models import Account, Household

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Ledger:
    """One household with a card and a checking account."""

    def __init__(
        self,
        session: AsyncSession,
        household: Household,
        card: Account,
        checking: Account,
    ) -> None:
        self.session = session
        self.household = household
        self.card = card
        self.checking = checking

    async def add(
        self,
        transaction_type: str,
        amount_minor: int,
        *,
        account: Account | None = None,
        **overrides: Any,
    ) -> int:
        row = await make_transaction(
            self.session,
            account or self.card,
            transaction_type=transaction_type,
            amount_minor=amount_minor,
            **overrides,
        )
        return row.id

    def filter(self, **overrides: Any) -> MetricFilter:
        return MetricFilter(household_id=self.household.id, **overrides)


@pytest_asyncio.fixture
async def ledger(session: AsyncSession) -> Ledger:
    household = await make_household(session)
    card = await make_account(session, household, display_name="Card")
    checking = await make_account(
        session, household, account_type="checking", display_name="Checking"
    )
    return Ledger(session, household, card, checking)


async def test_gross_spend_sums_outflow_types_as_positive_magnitude(ledger):
    for kind, amount in [
        ("purchase", -100),
        ("fee", -20),
        ("interest", -3),
        ("cash_advance", -4000),
        ("adjustment", -7),
    ]:
        await ledger.add(kind, amount)

    assert await gross_spend(ledger.session, ledger.filter()) == 4123


async def test_refund_reduces_net_spend_and_not_gross(ledger):
    await ledger.add("purchase", -1000)
    await ledger.add("refund", 300)

    criteria = ledger.filter()
    assert await gross_spend(ledger.session, criteria) == 1000
    assert await refunds(ledger.session, criteria) == 300
    assert await net_spend(ledger.session, criteria) == 700


async def test_card_payment_and_transfer_are_excluded_from_spend(ledger):
    await ledger.add("card_payment", -500, account=ledger.checking)
    await ledger.add("transfer", -700, account=ledger.checking)

    assert await gross_spend(ledger.session, ledger.filter()) == 0
    assert await net_spend(ledger.session, ledger.filter()) == 0


async def test_unpaired_checking_debit_typed_other_is_excluded_from_spend(ledger):
    await ledger.add("other", -900, account=ledger.checking)
    await ledger.add("other", 50, account=ledger.checking)

    result = await summary(ledger.session, ledger.filter())

    assert result.gross_spend_minor == 0
    assert (result.other_count, result.other_outflow_minor) == (2, 900)


async def test_income_is_reported_separately_and_not_netted(ledger):
    await ledger.add("purchase", -1000)
    await ledger.add("income", 5000, account=ledger.checking)

    assert await income(ledger.session, ledger.filter()) == 5000
    assert await net_spend(ledger.session, ledger.filter()) == 1000


async def test_financing_cost_is_interest_plus_card_fees_only(ledger):
    await ledger.add("interest", -10)
    await ledger.add("interest", -5, account=ledger.checking)
    await ledger.add("fee", -200)
    await ledger.add("fee", -3000, account=ledger.checking)

    assert await financing_cost(ledger.session, ledger.filter()) == 215
    assert await gross_spend(ledger.session, ledger.filter()) == 3215


async def test_non_spend_activity_counts_each_pair_once(ledger):
    await ledger.add("card_payment", -500, account=ledger.checking)
    await ledger.add("card_payment", 500)
    await ledger.add("transfer", -70, account=ledger.checking)
    await ledger.add("transfer", 70)

    assert await non_spend_activity(ledger.session, ledger.filter()) == 570


async def test_review_rows_are_left_out_and_counted(ledger):
    await ledger.add("purchase", -100, status="unassigned")
    await ledger.add("purchase", -200, status="review")
    await ledger.add("other", -300, status="review")

    result = await summary(ledger.session, ledger.filter())

    assert result.gross_spend_minor == 100
    assert result.review_count == 2
    assert result.other_count == 0
    assert await breakdown(ledger.session, ledger.filter(), "account", "gross") == [
        Row(ledger.card.id, "Card", 100)
    ]


async def test_posting_date_is_default_basis(ledger):
    await ledger.add(
        "purchase", -100, txn_date=date(2026, 1, 31), posting_date=date(2026, 2, 2)
    )
    february = ledger.filter(date_from=date(2026, 2, 1))

    assert await gross_spend(ledger.session, february) == 100
    assert await breakdown(ledger.session, ledger.filter(), "month", "gross") == [
        Row(date(2026, 2, 1), "2026-02", 100)
    ]


async def test_transaction_date_basis_moves_a_row_across_a_month_boundary(ledger):
    await ledger.add(
        "purchase", -100, txn_date=date(2026, 1, 31), posting_date=date(2026, 2, 2)
    )
    await ledger.add("purchase", -5, txn_date=None, posting_date=date(2026, 2, 3))
    criteria = ledger.filter(date_basis="transaction")

    assert await breakdown(ledger.session, criteria, "month", "gross") == [
        Row(date(2026, 1, 1), "2026-01", 100),
        Row(date(2026, 2, 1), "2026-02", 5),
    ]


async def test_date_range_is_inclusive_on_both_ends(ledger):
    for day, amount in [(9, -1), (10, -20), (20, -300), (21, -4000)]:
        await ledger.add("purchase", amount, txn_date=date(2026, 1, day))
    criteria = ledger.filter(date_from=date(2026, 1, 10), date_to=date(2026, 1, 20))

    assert await gross_spend(ledger.session, criteria) == 320


async def test_filter_by_person_account_category_merchant(ledger):
    session, household_id = ledger.session, ledger.household.id
    person = await make_person(session, ledger.household)
    other_card = await make_account(session, ledger.household, person)
    category = await make_category(session, household_id)
    merchant = await make_merchant(session, household_id)
    await ledger.add("purchase", -1, account=other_card)
    await ledger.add("purchase", -20, category_id=category.id)
    await ledger.add("purchase", -300, merchant_id=merchant.id)

    for criteria, expected in [
        (ledger.filter(person_ids=frozenset({person.id})), 1),
        (ledger.filter(account_ids=frozenset({ledger.card.id})), 320),
        (ledger.filter(category_ids=frozenset({category.id})), 20),
        (ledger.filter(merchant_ids=frozenset({merchant.id})), 300),
        (ledger.filter(person_ids=frozenset()), 321),
    ]:
        assert await gross_spend(session, criteria) == expected


async def test_filter_includes_child_categories_and_child_merchants(ledger):
    session, household_id = ledger.session, ledger.household.id
    top = await make_category(session, household_id, name="Food")
    child = await make_category(session, household_id, parent_id=top.id)
    chain = await make_merchant(session, household_id)
    branch = await make_merchant(session, household_id, parent_merchant_id=chain.id)
    await ledger.add("purchase", -1, category_id=top.id, merchant_id=chain.id)
    await ledger.add("purchase", -20, category_id=child.id, merchant_id=branch.id)
    await ledger.add("purchase", -300)

    by_top = ledger.filter(category_ids=frozenset({top.id}))
    by_child = ledger.filter(category_ids=frozenset({child.id}))
    by_chain = ledger.filter(merchant_ids=frozenset({chain.id}))

    assert await gross_spend(session, by_top) == 21
    assert await gross_spend(session, by_child) == 20
    assert await gross_spend(session, by_chain) == 21
    assert await breakdown(session, ledger.filter(), "top_category", "gross") == [
        Row(None, "Uncategorized", 300),
        Row(top.id, "Food", 21),
    ]


async def test_filter_by_uncategorized_and_transaction_type(ledger):
    category = await make_category(ledger.session, ledger.household.id)
    await ledger.add("purchase", -1, category_id=category.id)
    await ledger.add("purchase", -20)
    await ledger.add("fee", -300)
    both = ledger.filter(uncategorized=True, category_ids=frozenset({category.id}))

    for criteria, expected in [
        (ledger.filter(uncategorized=True), 320),
        (ledger.filter(transaction_types=frozenset({"fee"})), 300),
        (both, 321),
    ]:
        assert await gross_spend(ledger.session, criteria) == expected


async def test_breakdown_by_category_has_uncategorized_row(ledger):
    category = await make_category(ledger.session, ledger.household.id, name="Food")
    await ledger.add("purchase", -50, category_id=category.id)
    await ledger.add("purchase", -70)

    assert await breakdown(ledger.session, ledger.filter(), "category", "gross") == [
        Row(None, "Uncategorized", 70),
        Row(category.id, "Food", 50),
    ]


async def test_breakdown_net_subtracts_refund_in_same_category(ledger):
    category = await make_category(ledger.session, ledger.household.id, name="Food")
    merchant = await make_merchant(
        ledger.session, ledger.household.id, canonical_name="SHOP"
    )
    values = {"category_id": category.id, "merchant_id": merchant.id}
    await ledger.add("purchase", -1000, **values)
    await ledger.add("refund", 400, **values)

    for dimension, key, label in [
        ("category", category.id, "Food"),
        ("merchant", merchant.id, "SHOP"),
    ]:
        net = await breakdown(ledger.session, ledger.filter(), dimension, "net")
        gross = await breakdown(ledger.session, ledger.filter(), dimension, "gross")
        assert net == [Row(key, label, 600)]
        assert gross == [Row(key, label, 1000)]


async def test_breakdown_orders_by_amount_then_label_and_takes_a_limit(ledger):
    for name, amount in [("B", -5), ("C", -9), ("A", -5)]:
        merchant = await make_merchant(
            ledger.session, ledger.household.id, canonical_name=name
        )
        await ledger.add("purchase", amount, merchant_id=merchant.id)

    rows = await breakdown(
        ledger.session, ledger.filter(), "merchant", "gross", limit=2
    )

    assert [row.label for row in rows] == ["C", "A"]


async def test_trend_has_every_month_in_the_range_for_each_key(ledger):
    category = await make_category(ledger.session, ledger.household.id, name="Food")
    await ledger.add(
        "purchase", -50, category_id=category.id, txn_date=date(2026, 1, 5)
    )
    await ledger.add("purchase", -70, txn_date=date(2026, 3, 5))
    jan, feb, mar, apr = (date(2026, month, 1) for month in range(1, 5))

    rows = await trend(ledger.session, ledger.filter(), "category", "gross")
    wider = await trend(
        ledger.session,
        ledger.filter(date_to=date(2026, 4, 1)),
        "category",
        "gross",
    )

    assert rows == [
        TrendRow(jan, category.id, "Food", 50),
        TrendRow(jan, None, "Uncategorized", 0),
        TrendRow(feb, category.id, "Food", 0),
        TrendRow(feb, None, "Uncategorized", 0),
        TrendRow(mar, category.id, "Food", 0),
        TrendRow(mar, None, "Uncategorized", 70),
    ]
    assert [row.month for row in wider][-2:] == [apr, apr]


async def test_metrics_never_read_other_household_rows(ledger):
    other = await make_household(ledger.session)
    account = await make_account(ledger.session, other)
    for kind, amount in [("purchase", -100), ("income", 100), ("other", -1)]:
        await make_transaction(
            ledger.session, account, transaction_type=kind, amount_minor=amount
        )
    criteria = ledger.filter(account_ids=frozenset({account.id}))

    for scoped in (ledger.filter(), criteria):
        result = await summary(ledger.session, scoped)
        assert (result.gross_spend_minor, result.income_minor) == (0, 0)
        assert result.other_count == 0
        assert await breakdown(ledger.session, scoped, "account", "gross") == []
        assert await trend(ledger.session, scoped, "account", "gross") == []
