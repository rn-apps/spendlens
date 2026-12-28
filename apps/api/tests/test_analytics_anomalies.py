"""Spikes, over plain values."""

from datetime import date

from spendlens_api.analytics.anomalies import Spike, detect_spikes


def _months(*amounts: int) -> dict[date, int]:
    """Net spend of consecutive months from January 2026."""
    return {date(2026, month, 1): amount for month, amount in enumerate(amounts, 1)}


def test_spike_flagged_when_over_one_and_a_half_times_baseline_and_floor():
    spikes = detect_spikes({7: _months(*[10000] * 6, 15001)})

    assert spikes == [Spike(7, date(2026, 7, 1), 15001, 10000, ())]


def test_exactly_one_and_a_half_times_is_not_a_spike():
    assert detect_spikes({7: _months(*[10000] * 6, 15000)}) == []


def test_below_absolute_floor_is_not_a_spike():
    assert detect_spikes({7: _months(*[1000] * 6, 5999)}) == []
    assert detect_spikes({7: _months(*[1000] * 6, 6000)}) != []


def test_fewer_than_three_baseline_months_gives_no_spike():
    assert detect_spikes({7: _months(100, 100, 90000)}) == []
    assert detect_spikes({7: _months(100, 100, 100, 90000)}) != []


def test_empty_baseline_months_count_as_zero():
    # Another category's history puts the empty months inside the data's range.
    data = {7: {date(2026, 7, 1): 9000}, 8: _months(*[100] * 6)}
    data[7][date(2026, 1, 1)] = 6000

    assert detect_spikes(data) == [Spike(7, date(2026, 7, 1), 9000, 1000, ())]


def test_month_without_net_spend_is_not_a_spike_over_a_negative_baseline():
    assert detect_spikes({7: _months(-9000, -9000, -9000, 0)}) == []
