"""The savings detectors, over plain values."""

from datetime import date

from spendlens_api.analytics.recurring import RecurringSeries, StepUp
from spendlens_api.analytics.rows import LedgerRow
from spendlens_api.analytics.savings import (
    OPPORTUNITY_TYPES,
    CategoryInfo,
    creep,
    discretionary_overspend,
    duplicated_services,
    interest_and_fees,
    price_increases,
    unused_subscriptions,
)

AS_OF = date(2026, 12, 31)


def series(merchant_id=1, amount=1000, cadence="monthly", **overrides):
    values = {
        "merchant_id": merchant_id,
        "merchant_name": f"MERCHANT {merchant_id}",
        "cadence": cadence,
        "charge_ids": (merchant_id * 10, merchant_id * 10 + 1),
        "last_billed": AS_OF,
        "typical_amount_minor": amount,
        "annual_cost_minor": amount * (12 if cadence == "monthly" else 1),
        "active": True,
        "step_up": None,
    }
    return RecurringSeries(**(values | overrides))


def row(row_id, on, amount, *, category=1, kind="purchase", account=1):
    return LedgerRow(
        id=row_id,
        account_id=account,
        posting_date=on,
        txn_date=on,
        on=on,
        amount_minor=amount,
        transaction_type=kind,
        merchant_id=None,
        merchant_name=None,
        category_id=category,
        description="EXAMPLE",
        person_id=1,
    )


def monthly_rows(amounts, *, category=1, year=2026):
    """One purchase in each of the months ending December of *year*."""
    first = 13 - len(amounts)
    return [
        row(month, date(year, month, 10), -amount, category=category)
        for month, amount in enumerate(amounts, start=first)
    ]


def test_unused_subscription_effect_is_amount_times_twelve_for_monthly():
    (found,) = unused_subscriptions([series(amount=1500)], {})
    assert found.est_annual_effect_minor == 18000
    assert found.key == "merchant:1"
    assert "MERCHANT 1" in found.title


def test_unused_subscription_effect_is_one_charge_for_annual():
    (found,) = unused_subscriptions([series(amount=9900, cadence="annual")], {})
    assert found.est_annual_effect_minor == 9900


def test_unused_subscription_skips_inactive_series_and_bills():
    bills = dict(enumerate(("housing", "utilities", "insurance", "fees"), start=1))
    found = [series(merchant_id) for merchant_id in bills]
    found.append(series(5, active=False))
    assert unused_subscriptions(found, bills) == []


def test_duplicated_services_effect_is_sum_minus_largest():
    found = [series(1, 1000), series(2, 1500), series(3, 700)]
    (duplicate,) = duplicated_services(found, {1: 7, 2: 7, 3: 7})
    assert duplicate.est_annual_effect_minor == (1000 + 700) * 12
    assert duplicate.key == "category:7"
    assert set(duplicate.evidence_transaction_ids) == {10, 11, 20, 21, 30, 31}


def test_duplicated_services_skips_series_without_category():
    assert duplicated_services([series(1), series(2)], {1: None, 2: None}) == []


def test_an_ended_series_is_no_duplicate_and_has_no_price_rise():
    ended = series(2, active=False, step_up=StepUp(1000, 1300, 11))
    assert duplicated_services([series(1), ended], {1: 7, 2: 7}) == []
    assert price_increases([ended]) == []


def test_creep_flagged_over_ten_percent_and_floor_in_the_longest_window():
    rows = monthly_rows([10000] * 12, year=2025) + [
        row(100 + month, date(2026, month, 10), -20000) for month in range(1, 13)
    ]
    found = creep(rows, {1: "Groceries"}, as_of=AS_OF)
    assert [o.key for o in found] == ["category:1:12m"]

    rows = monthly_rows([10000] * 9 + [20000] * 3)
    assert [o.key for o in creep(rows, {1: "G"}, as_of=AS_OF)] == [
        "category:1:6m",
    ]
    # More than ten percent but under the floor, then over the floor only.
    assert creep(monthly_rows([1000] * 9 + [2000] * 3), {1: "G"}, as_of=AS_OF) == []
    assert creep(monthly_rows([100000] * 9 + [105000] * 3), {1: "G"}, as_of=AS_OF) == []


def test_creep_window_without_enough_history_is_skipped():
    rows = monthly_rows([10000] * 3 + [20000] * 3)
    assert [o.key for o in creep(rows, {1: "G"}, as_of=AS_OF)] == ["category:1:3m"]


def test_creep_needs_spending_in_more_than_half_the_months():
    # A yearly bill first paid in the recent year is not a trend.
    bill = [*monthly_rows([0] * 12, year=2025), row(50, date(2026, 7, 5), -1500000)]
    assert creep(bill, {1: "Property tax"}, as_of=AS_OF) == []

    def spent_in(months):
        return monthly_rows([0] * 12, year=2025) + [
            row(100 + month, date(2026, month, 10), -20000) for month in months
        ]

    assert creep(spent_in(range(1, 7)), {1: "G"}, as_of=AS_OF) == []
    # Two late trips are no trend over a shorter window either.
    assert creep(spent_in((11, 12)), {1: "Flights"}, as_of=AS_OF) == []
    (found,) = creep(spent_in(range(1, 8)), {1: "G"}, as_of=AS_OF)
    assert found.key == "category:1:12m"


def test_creep_effect_is_annualised_monthly_increase():
    rows = monthly_rows([10000] * 3 + [20000] * 3)
    (found,) = creep(rows, {1: "G"}, as_of=AS_OF)
    assert found.est_annual_effect_minor == (60000 - 30000) * 12 // 3
    assert found.evidence_transaction_ids == (10, 11, 12)


def test_discretionary_overspend_only_for_discretionary_categories_with_target():
    rows = monthly_rows([20000] * 3, category=1)
    rows += monthly_rows([20000] * 3, category=2)
    rows += monthly_rows([20000] * 3, category=3)
    categories = {
        1: CategoryInfo("Dining", discretionary=True),
        2: CategoryInfo("Groceries", discretionary=False),
        3: CategoryInfo("Games", discretionary=True),
    }
    (found,) = discretionary_overspend(
        rows, categories, {1: 15000, 2: 15000}, as_of=AS_OF
    )
    assert found.key == "category:1"
    assert found.est_annual_effect_minor == (20000 - 15000) * 12


def test_discretionary_overspend_with_empty_targets_returns_nothing():
    categories = {1: CategoryInfo("Dining", discretionary=True)}
    rows = monthly_rows([20000] * 3)
    assert discretionary_overspend(rows, categories, {}, as_of=AS_OF) == []


def test_interest_and_fees_scaled_to_365_days():
    rows = [
        row(1, AS_OF, -1000, kind="interest"),
        row(2, AS_OF, -500, kind="fee"),
        row(3, AS_OF, -900, kind="purchase"),
        row(4, AS_OF, -100, kind="fee", account=2),
    ]
    found = interest_and_fees(rows, {1: "card", 2: "bank"}, days=59)
    assert [(o.key, o.est_annual_effect_minor) for o in found] == [
        ("account:1", 1500 * 365 // 59),
        ("account:2", 100 * 365 // 59),
    ]
    assert found[0].evidence_transaction_ids == (1, 2)


def test_price_increase_effect_is_difference_times_charges_per_year():
    step = StepUp(1000, 1300, 11)
    found = price_increases(
        [series(1, step_up=step), series(2, cadence="annual", step_up=step), series(3)]
    )
    assert [o.est_annual_effect_minor for o in found] == [3600, 300]


def test_every_opportunity_has_evidence_assumptions_and_uncertainty():
    subscription = series(1, step_up=StepUp(900, 1000, 11))
    categories = {1: CategoryInfo("Dining", discretionary=True)}
    rows = monthly_rows([10000] * 3 + [20000] * 3)
    found = [
        *unused_subscriptions([subscription], {}),
        *duplicated_services([subscription, series(2)], {1: 1, 2: 1}),
        *creep(rows, {1: "Dining"}, as_of=AS_OF),
        *discretionary_overspend(rows, categories, {1: 100}, as_of=AS_OF),
        *interest_and_fees([row(1, AS_OF, -5, kind="fee")], {1: "card"}, days=365),
        *price_increases([subscription]),
    ]
    assert {o.type for o in found} == set(OPPORTUNITY_TYPES)
    for each in found:
        assert each.evidence_transaction_ids
        assert each.assumptions.endswith(".")
        assert each.uncertainty in {"low", "medium", "high"}


def test_detector_list_has_no_refund_not_received_type():
    assert OPPORTUNITY_TYPES == (
        "unused_subscription",
        "duplicated_service",
        "creep",
        "discretionary_overspend",
        "interest_and_fees",
        "price_increase",
    )
