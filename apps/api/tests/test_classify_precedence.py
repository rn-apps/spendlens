"""Which category one transaction gets."""

from typing import Any

import pytest

from spendlens_api.ledger.classify import Decision, decide, merchant_category
from spendlens_api.ledger.rules import Rule, TransactionValues
from spendlens_api.ledger.taxonomy import read_taxonomy

CATEGORY_IDS = {entry.slug: number for number, entry in enumerate(read_taxonomy(), 1)}


def txn(**values: Any) -> TransactionValues:
    defaults: dict[str, Any] = {
        "transaction_type": "purchase",
        "amount_minor": -1000,
        "account_id": 1,
        "merchant_id": 1,
        "description": "MADE UP STORE",
        "category_id": None,
        "category_source": None,
    }
    return TransactionValues(**(defaults | values))


def rule(rule_id: int = 1, **values: Any) -> Rule:
    defaults: dict[str, Any] = {
        "priority": 1,
        "target_category_id": 100 + rule_id,
        "merchant_id": 1,
    }
    return Rule(rule_id, **(defaults | values))


def test_manual_category_is_never_replaced():
    manual = txn(category_id=7, category_source="manual")
    assert decide(manual, 8, [rule()], 9) == Decision(7, "manual", None)


def test_rule_beats_merchant_default():
    assert decide(txn(), 8, [rule()], None) == Decision(101, "rule", 1)


def test_merchant_default_beats_suggestion():
    assert decide(txn(), 8, [], 9) == Decision(8, "merchant", None)


def test_suggestion_used_only_when_nothing_else_matches():
    miss = rule(merchant_id=2)
    assert decide(txn(), None, [miss], 9) == Decision(9, "suggestion", None)


def test_no_match_gives_no_category():
    stale = txn(category_id=7, category_source="rule")
    assert decide(stale, None, [], None) == Decision(None, None, None)


def test_lowest_priority_number_wins_among_matching_rules():
    rules = [rule(1, priority=5), rule(2, priority=1), rule(3, priority=3)]
    assert decide(txn(), None, rules, None).rule_id == 2


def test_equal_priority_goes_to_lower_rule_id():
    assert decide(txn(), None, [rule(4), rule(2)], None).rule_id == 2


def test_rule_needs_every_set_condition():
    full = rule(
        description_contains="up st",
        amount_min_minor=1,
        amount_max_minor=2000,
        account_id=1,
    )
    assert decide(txn(), None, [full], None).rule_id == 1
    for change in (
        {"merchant_id": 2},
        {"description": "ELSEWHERE"},
        {"amount_minor": -3000},
        {"account_id": 2},
    ):
        assert decide(txn(**change), None, [full], None).rule_id is None


def test_rule_with_no_conditions_is_rejected():
    with pytest.raises(ValueError, match="condition"):
        rule(merchant_id=None)


def test_inactive_rule_is_ignored():
    assert decide(txn(), 8, [rule(active=False)], None).source == "merchant"


def test_amount_range_is_inclusive_and_uses_absolute_amount():
    ranged = rule(merchant_id=None, amount_min_minor=500, amount_max_minor=1000)
    for amount, matched in (
        (-500, True),
        (-1000, True),
        (1000, True),
        (-499, False),
        (-1001, False),
    ):
        found = decide(txn(amount_minor=amount), None, [ranged], None)
        assert (found.rule_id == 1) is matched


@pytest.mark.parametrize("kind", ["card_payment", "transfer", "adjustment", "other"])
def test_non_classifiable_types_get_no_category(kind: str):
    row = txn(transaction_type=kind, category_id=7, category_source="merchant")
    assert decide(row, 8, [rule()], 9) == Decision(None, None, None)


@pytest.mark.parametrize(
    ("kind", "description", "slug"),
    [
        ("fee", "ANNUAL MEMBERSHIP FEE", "fees/annual-fees"),
        ("fee", "MONTHLY SERVICE FEE", "fees/bank-fees"),
        ("interest", "PURCHASE INTEREST CHARGE", "fees/interest"),
        ("income", "ACME PAYROLL", "income/salary"),
        ("income", "Interest Payment", "income/interest-income"),
        ("income", "REBATE", "income/other-income"),
    ],
)
def test_fee_interest_and_income_rows_have_fixed_categories(
    kind: str, description: str, slug: str
):
    row = txn(transaction_type=kind, description=description)
    assert merchant_category(row, None, 8, CATEGORY_IDS) == CATEGORY_IDS[slug]
    assert merchant_category(row, 5, 8, CATEGORY_IDS) == 5


def test_merchant_category_prefers_own_value_over_the_inherited_one():
    assert merchant_category(txn(), 5, 8, CATEGORY_IDS) == 5
    assert merchant_category(txn(), None, 8, CATEGORY_IDS) == 8
