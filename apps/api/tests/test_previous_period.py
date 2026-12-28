"""Which period a period is compared with."""

from datetime import date

import pytest

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.ledger.queries import previous_period


def _range(date_from: str | None, date_to: str | None) -> MetricFilter:
    return MetricFilter(
        household_id=1,
        date_from=None if date_from is None else date.fromisoformat(date_from),
        date_to=None if date_to is None else date.fromisoformat(date_to),
    )


@pytest.mark.parametrize(
    ("date_from", "date_to", "previous_from", "previous_to"),
    [
        ("2026-12-01", "2026-12-28", "2026-11-01", "2026-11-28"),
        ("2026-11-01", "2026-11-30", "2026-10-01", "2026-10-31"),
        ("2026-01-01", "2026-03-31", "2025-10-01", "2025-12-31"),
        ("2026-03-01", "2026-03-30", "2026-02-01", "2026-02-28"),
        ("2026-02-01", "2026-02-28", "2026-01-01", "2026-01-31"),
        # A leap year, so 28 February is not the end of the month.
        ("2024-02-01", "2024-02-28", "2024-01-01", "2024-01-28"),
        # Thirteen months.
        ("2025-12-01", "2026-12-28", "2024-11-01", "2025-11-28"),
    ],
)
def test_a_period_from_the_first_of_a_month_moves_by_calendar_months(
    date_from, date_to, previous_from, previous_to
):
    assert previous_period(_range(date_from, date_to)) == _range(
        previous_from, previous_to
    )


def test_any_other_closed_range_keeps_its_number_of_days():
    assert previous_period(_range("2026-01-10", "2026-01-19")) == _range(
        "2025-12-31", "2026-01-09"
    )


@pytest.mark.parametrize(
    ("date_from", "date_to"),
    [(None, "2026-02-28"), ("2026-02-01", None), (None, None)],
)
def test_an_open_range_has_no_previous_period(date_from, date_to):
    assert previous_period(_range(date_from, date_to)) is None


def test_the_other_filters_are_kept():
    criteria = MetricFilter(
        household_id=1,
        date_from=date(2026, 2, 1),
        date_to=date(2026, 2, 28),
        date_basis="transaction",
        account_ids=frozenset({3, 4}),
    )

    previous = previous_period(criteria)

    assert previous is not None
    assert previous.account_ids == frozenset({3, 4})
    assert previous.date_basis == "transaction"
