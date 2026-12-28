from decimal import Decimal

import pytest

from spendlens_api.money import account_sign, format_minor, from_minor, to_minor


def test_to_minor_converts_decimal_to_integer():
    result = to_minor(Decimal("12.34"), "USD")

    assert result == 1234
    assert type(result) is int


def test_to_minor_rejects_float():
    with pytest.raises(TypeError):
        to_minor(12.34, "USD")  # pyright: ignore[reportArgumentType]


def test_to_minor_rejects_excess_precision():
    with pytest.raises(ValueError, match="1.005"):
        to_minor(Decimal("1.005"), "USD")


@pytest.mark.parametrize("text", ["NaN", "Infinity"])
def test_to_minor_rejects_non_finite(text: str):
    with pytest.raises(ValueError, match="finite"):
        to_minor(Decimal(text), "USD")


def test_to_minor_handles_zero_and_three_digit_currencies():
    assert to_minor(Decimal(500), "JPY") == 500
    assert to_minor(Decimal("1.234"), "KWD") == 1234
    with pytest.raises(ValueError, match="1.5"):
        to_minor(Decimal("1.5"), "JPY")


@pytest.mark.parametrize(
    ("value", "currency"),
    [("0", "USD"), ("-12.34", "USD"), ("9999999.99", "EUR"), ("7", "JPY")]
    + [("-0.001", "KWD")],
)
def test_from_minor_round_trips(value: str, currency: str):
    amount = Decimal(value)

    assert from_minor(to_minor(amount, currency), currency) == amount


def test_account_sign_flips_card_charge():
    assert account_sign("card", Decimal("25.00"), "flipped") == Decimal("-25.00")


def test_account_sign_as_is_keeps_sign():
    assert account_sign("checking", Decimal("-25.00"), "as_is") == Decimal("-25.00")


@pytest.mark.parametrize(
    ("minor", "currency", "expected"),
    [
        (-123456, "USD", "-1,234.56"),
        (5, "USD", "0.05"),
        (1234567, "JPY", "1,234,567"),
        (1234567, "KWD", "1,234.567"),
    ],
)
def test_format_minor(minor: int, currency: str, expected: str):
    assert format_minor(minor, currency) == expected


def test_money_unknown_currency_raises():
    with pytest.raises(ValueError, match="XXX"):
        to_minor(Decimal(1), "XXX")
    with pytest.raises(ValueError, match="XXX"):
        from_minor(1, "XXX")
    with pytest.raises(ValueError, match="XXX"):
        format_minor(1, "XXX")
