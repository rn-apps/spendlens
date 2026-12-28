"""Pairing card payments with checking debits, over plain values."""

from datetime import date, timedelta

from spendlens_api.ledger.transfers import Movement, Pair, match_card_payments

CHECKING, CARD = 1, 2
DAY = date(2026, 3, 10)


def movement(
    transaction_id: int, account_id: int, amount_minor: int, days: int = 0
) -> Movement:
    return Movement(
        transaction_id,
        account_id,
        amount_minor,
        "USD",
        DAY + timedelta(days=days),
    )


def test_card_payment_pairs_equal_amount_within_five_days():
    debits = [movement(1, CHECKING, -5000), movement(3, CHECKING, -700, days=5)]
    credits = [movement(2, CARD, 5000, days=5), movement(4, CARD, 700)]

    assert match_card_payments(debits, credits) == [Pair(1, 2), Pair(3, 4)]


def test_card_payment_six_days_apart_is_not_paired():
    debits = [movement(1, CHECKING, -5000)]

    assert match_card_payments(debits, [movement(2, CARD, 5000, days=6)]) == []
    assert match_card_payments(debits, [movement(2, CARD, 5000, days=-6)]) == []


def test_card_payment_unequal_amount_by_one_minor_unit_is_not_paired():
    debits = [movement(1, CHECKING, -5000)]

    assert match_card_payments(debits, [movement(2, CARD, 5001)]) == []


def test_card_payment_two_equal_debits_is_ambiguous_not_paired():
    debits = [movement(1, CHECKING, -5000), movement(3, CHECKING, -5000, days=4)]

    assert match_card_payments(debits, [movement(2, CARD, 5000)]) == []


def test_card_payment_two_credits_one_debit_is_ambiguous_not_paired():
    credits = [movement(2, CARD, 5000), movement(4, CARD, 5000, days=4)]

    assert match_card_payments([movement(1, CHECKING, -5000)], credits) == []


def test_card_payment_same_account_is_not_paired():
    debits = [movement(1, CHECKING, -5000)]

    assert match_card_payments(debits, [movement(2, CHECKING, 5000)]) == []


def test_card_payment_unequal_currency_is_not_paired():
    credit = Movement(2, CARD, 5000, "EUR", DAY)

    assert match_card_payments([movement(1, CHECKING, -5000)], [credit]) == []
