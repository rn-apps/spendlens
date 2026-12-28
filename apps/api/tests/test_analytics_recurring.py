"""Recurring series and price step-ups, over plain values."""

from dataclasses import replace
from datetime import date, timedelta
from itertools import count

from spendlens_api.analytics.recurring import (
    ChargeRow,
    RecurringSeries,
    StepUp,
    detect_series,
)

_ids = count(1)
_START = date(2026, 1, 5)


def _charges(*amounts: int, gap: int = 30, merchant_id: int = 1) -> list[ChargeRow]:
    """Purchases of the given magnitudes, *gap* days apart."""
    return [
        ChargeRow(
            id=next(_ids),
            merchant_id=merchant_id,
            merchant_name=f"Merchant {merchant_id}",
            charged_on=_START + timedelta(days=gap * index),
            amount_minor=-amount,
        )
        for index, amount in enumerate(amounts)
    ]


def _detect(rows: list[ChargeRow], as_of: date = _START) -> list[RecurringSeries]:
    return detect_series(rows, as_of=as_of)


def test_monthly_series_three_charges_within_ten_percent_is_detected():
    rows = _charges(1000, 1100, 1000)

    [series] = _detect(rows)

    assert series.cadence == "monthly"
    assert series.charge_ids == tuple(row.id for row in rows)
    assert series.merchant_name == "Merchant 1"
    assert series.annual_cost_minor == 12000
    assert series.step_up is None


def test_two_monthly_charges_are_not_a_series():
    assert _detect(_charges(1000, 1000)) == []


def test_amount_eleven_percent_off_median_breaks_the_series():
    assert _detect(_charges(1000, 1110, 1000)) == []
    assert _detect(_charges(1000, 1000, 890)) == []


def test_gap_of_36_days_breaks_monthly_cadence():
    assert _detect(_charges(1000, 1000, 1000, gap=36)) == []
    assert _detect(_charges(1000, 1000, 1000, gap=35)) != []


def test_annual_series_two_charges_one_year_apart_is_detected():
    [series] = _detect(_charges(9900, 9900, gap=365))

    assert (series.cadence, series.annual_cost_minor) == ("annual", 9900)


def test_two_charges_four_days_apart_are_not_a_series():
    assert _detect(_charges(1000, 1000, gap=4)) == []


def test_different_merchants_never_join_one_series():
    rows = [*_charges(1000, 1000, merchant_id=1), *_charges(1000, merchant_id=2)]

    assert _detect(rows) == []


def test_series_reports_last_billed_and_median_amount():
    rows = _charges(1000, 1040, 1020)

    [series] = _detect(list(reversed(rows)))

    assert series.last_billed == rows[-1].charged_on
    assert series.typical_amount_minor == 1020


def test_series_is_active_within_one_and_a_half_intervals():
    monthly = _charges(1000, 1000, 1000)
    annual = _charges(1000, 1000, gap=365, merchant_id=2)

    for rows, days in [(monthly, 45), (annual, 547)]:
        last = rows[-1].charged_on
        assert _detect(rows, last + timedelta(days=days))[0].active
        assert not _detect(rows, last + timedelta(days=days + 1))[0].active


def test_step_up_detected_when_new_level_is_over_ten_percent_higher():
    [series] = _detect(_charges(1000, 1000, 1000, 1200))

    assert series.step_up is not None
    # The series costs what its current level costs.
    assert series.typical_amount_minor == 1200
    assert series.annual_cost_minor == 14400


def test_step_up_not_detected_for_a_price_drop():
    assert _detect(_charges(1200, 1200, 1200, 1000)) == []


def test_step_up_reports_old_new_and_first_charge_at_new_amount():
    rows = _charges(800, 800, 1000, 1000, 1200, 1200)

    [series] = _detect(rows)

    assert series.step_up == StepUp(1000, 1200, rows[4].id)


def test_amounts_that_hold_no_level_are_not_a_step_up():
    assert _detect(_charges(1000, 3000, 800, 800, 2000)) == []


def test_a_break_long_ago_does_not_hide_a_series():
    old = _charges(1000, 1000, 1000)
    recent = [
        replace(row, charged_on=row.charged_on + timedelta(days=200))
        for row in _charges(1000, 1000, 1000)
    ]

    [series] = _detect(old + recent)

    assert series.charge_ids == tuple(row.id for row in recent)


def test_the_latest_price_counts_once_it_has_held():
    rows = _charges(3000, 500, 1000, 1000, 1000)

    [series] = _detect(rows)

    assert series.charge_ids == tuple(row.id for row in rows[2:])
    assert series.typical_amount_minor == 1000


def test_a_lower_price_is_a_series_without_a_step_up():
    [series] = _detect(_charges(1000, 1000, 1000, 700, 700, 700))

    assert series.typical_amount_minor == 700
    assert series.step_up is None
