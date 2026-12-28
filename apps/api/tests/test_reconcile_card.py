"""The card statement equation and its terms, over plain values."""

from datetime import date

from spendlens_api.ingest.base import StatementSummary
from spendlens_api.ledger.reconcile import (
    Difference,
    Row,
    awaiting_rows,
    card_differences,
)

START, END = date(2026, 1, 1), date(2026, 1, 31)
FIELDS = {
    "opening_balance": 10000,
    "purchases": 5000,
    "fees": 900,
    "interest": 100,
    "cash_advances": 2000,
    "credits": 300,
    "payments": 4000,
    "closing_balance": 13700,
}
ROWS = {
    "purchase": -5000,
    "fee": -900,
    "interest": -100,
    "cash_advance": -2000,
    "refund": 300,
    "card_payment": 4000,
}


def _summary(
    fields: dict[str, int] | None = None, **extra: int | str
) -> StatementSummary:
    return StatementSummary("0000", START, END, dict(fields or FIELDS), extra)


def _row(kind: str, amount: int, day: date = date(2026, 1, 15)) -> Row:
    return Row(amount, kind, posting_date=day)


def _rows(**changed: int) -> list[Row]:
    return [_row(kind, amount) for kind, amount in (ROWS | changed).items()]


def test_card_equation_balanced_summary_has_no_exception():
    assert card_differences(_summary(), _rows()) == []


def test_card_equation_off_by_one_minor_unit_is_an_exception():
    summary = _summary(FIELDS | {"closing_balance": 13701})

    assert card_differences(summary, _rows()) == [Difference("equation", 13701, 13700)]


def test_card_terms_compared_with_row_sums():
    for kind, term in (
        ("purchase", "purchases"),
        ("fee", "fees"),
        ("interest", "interest"),
        ("cash_advance", "cash_advances"),
        ("refund", "credits"),
        ("card_payment", "payments"),
    ):
        rows = _rows(**{kind: ROWS[kind] + 1})

        (difference,) = card_differences(_summary(), rows)

        assert difference.term == term
        assert difference.expected == FIELDS[term]
        assert abs(difference.actual - difference.expected) == 1


def test_card_adjustment_rows_map_to_credits_and_fees():
    rows = _rows(refund=200, fee=-800)
    rows += [_row("adjustment", 100), _row("adjustment", -100)]

    assert card_differences(_summary(), rows) == []


def test_card_rows_outside_period_are_ignored():
    rows = [*_rows(), _row("purchase", -1, date(2026, 2, 1))]

    assert card_differences(_summary(), rows) == []


def test_card_statement_without_rows_is_awaiting_rows():
    assert awaiting_rows(_summary(), [])
    assert card_differences(_summary(), []) == []
    assert not awaiting_rows(_summary(), _rows())
    assert not awaiting_rows(_summary({"opening_balance": 1, "closing_balance": 1}), [])


def test_card_combined_payments_and_credits_and_balance_transfers():
    fields = {
        "opening_balance": 10000,
        "payments_credits": 4400,
        "purchases": 5000,
        "balance_transfers": 700,
        "closing_balance": 11300,
    }
    rows = [
        _row("purchase", -5000),
        _row("card_payment", 4000),
        _row("refund", 300),
        _row("adjustment", 100),
        _row("transfer", -700),
    ]

    assert card_differences(_summary(fields), rows) == []
    assert card_differences(_summary(fields), rows[:-1]) == [
        Difference("balance_transfers", 700, 0)
    ]


def test_card_combined_purchases_include_cash_advances():
    fields = {"opening_balance": 0, "purchases": 7000, "closing_balance": 7000}
    rows = [_row("purchase", -5000), _row("cash_advance", -2000)]

    summary = _summary(fields, purchases_include_cash=1)

    assert card_differences(summary, rows) == []


def test_card_combined_purchases_include_fees_without_a_fees_line():
    fields = {"opening_balance": 0, "purchases": 7000, "closing_balance": 7000}
    rows = [_row("purchase", -5000), _row("fee", -2000)]

    summary = _summary(fields, purchases_include_cash=1)

    assert card_differences(summary, rows) == []
    assert card_differences(_summary(fields), rows) != []


def test_card_review_rows_are_not_summed():
    rows = [*_rows(), Row(-1, "purchase", statement_id=1, status="review")]

    assert card_differences(_summary(), rows) == []


def test_card_row_of_the_statement_counts_whatever_its_date():
    rows = _rows(purchase=-4999)
    rows.append(Row(-1, "purchase", posting_date=date(2025, 12, 1), statement_id=1))

    assert card_differences(_summary(), rows) == []
