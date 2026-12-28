"""The checking equation and its terms, over plain values."""

from datetime import date

from spendlens_api.ingest.base import StatementSummary
from spendlens_api.ledger.reconcile import Difference, Row, checking_differences

START, END = date(2026, 1, 1), date(2026, 1, 31)


def _summary(closing: int = 12500) -> StatementSummary:
    fields = {
        "opening_balance": 10000,
        "deposits": 5000,
        "withdrawals": 2500,
        "closing_balance": closing,
    }
    return StatementSummary("0000", START, END, fields, {})


def _row(amount: int, kind: str = "other") -> Row:
    return Row(amount, kind, posting_date=date(2026, 1, 15))


ROWS = [_row(3000, "income"), _row(2000), _row(-2000, "purchase"), _row(-500, "fee")]


def test_checking_equation_balanced_has_no_difference():
    assert checking_differences(_summary(), ROWS) == []


def test_checking_closing_off_by_one_is_a_balance_movement_difference():
    assert checking_differences(_summary(closing=12501), ROWS) == [
        Difference("equation", 12501, 12500),
        Difference("balance_movement", 12501, 12500),
    ]


def test_checking_deposits_and_withdrawals_split_by_sign():
    rows = [*ROWS, _row(1), _row(-2)]

    found = {d.term: d.actual for d in checking_differences(_summary(), rows)}

    assert found == {"deposits": 5001, "withdrawals": 2502, "balance_movement": 12499}


def test_checking_paired_transfer_rows_still_count():
    rows = [
        _row(3000, "transfer"),
        _row(2000, "card_payment"),
        _row(-2000, "transfer"),
        _row(-500, "card_payment"),
    ]

    assert checking_differences(_summary(), rows) == []
