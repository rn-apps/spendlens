"""The transaction type sets and the metric filter."""

from dataclasses import FrozenInstanceError

import pytest

from spendlens_api.analytics.definitions import (
    NON_SPEND_TYPES,
    OUTFLOW_TYPES,
    REFUND_TYPES,
)
from spendlens_api.analytics.filters import MetricFilter


def test_outflow_types_are_purchase_fee_interest_cash_advance():
    assert set(OUTFLOW_TYPES) == {"purchase", "fee", "interest", "cash_advance"}


def test_non_spend_types_are_card_payment_and_transfer():
    assert set(NON_SPEND_TYPES) == {"card_payment", "transfer"}


def test_other_and_adjustment_are_in_no_spend_set():
    spend = {*OUTFLOW_TYPES, *REFUND_TYPES, *NON_SPEND_TYPES}
    assert not spend & {"other", "adjustment"}


def test_metric_filter_requires_household_id():
    with pytest.raises(TypeError):
        MetricFilter()  # pyright: ignore[reportCallIssue] - the point of the test


def test_metric_filter_is_frozen():
    criteria = MetricFilter(household_id=1)
    with pytest.raises(FrozenInstanceError):
        criteria.household_id = 2  # pyright: ignore[reportAttributeAccessIssue] - the point of the test
