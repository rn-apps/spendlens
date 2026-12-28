"""Money as integer minor units, and the sign helpers parsers share."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

SignConvention = Literal["as_is", "flipped"]

# ISO 4217 codes by the number of digits in their minor unit.
_CODES_BY_EXPONENT = {
    0: "BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF",
    2: (
        "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BMD BND BOB BOV "
        "BRL BSD BTN BWP BYN BZD CAD CDF CHE CHF CHW CNY COP COU CRC CUP CVE CZK "
        "DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GTQ GYD HKD HNL "
        "HTG HUF IDR ILS INR IRR JMD KES KGS KHR KPW KYD KZT LAK LBP LKR LRD LSL "
        "MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MXV MYR MZN NAD NGN NIO "
        "NOK NPR NZD PAB PEN PGK PHP PKR PLN QAR RON RSD RUB SAR SBD SCR SDG SEK "
        "SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TOP TRY TTD TWD TZS "
        "UAH USD USN UYU UZS VED VES WST XCD XCG YER ZAR ZMW ZWG"
    ),
    3: "BHD IQD JOD KWD LYD OMR TND",
}
_EXPONENTS = {
    code: exponent
    for exponent, codes in _CODES_BY_EXPONENT.items()
    for code in codes.split()
}


def _exponent(currency: str) -> int:
    try:
        return _EXPONENTS[currency]
    except KeyError:
        raise ValueError(f"unknown currency code {currency!r}") from None


def to_minor(value: Decimal, currency: str) -> int:
    """Convert `value` to integer minor units of `currency`.

    Raises `TypeError` if `value` is not a `Decimal`, and `ValueError` for an
    unknown currency, a non-finite value or more precision than the currency has.
    """
    if not isinstance(value, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance] - callers may be untyped
        raise TypeError(f"money must be a Decimal, got {type(value).__name__}")
    exponent = _exponent(currency)
    if not value.is_finite():
        raise ValueError(f"money must be finite, got {value}")
    numerator, denominator = value.as_integer_ratio()
    minor, remainder = divmod(numerator * 10**exponent, denominator)
    if remainder:
        raise ValueError(f"{value} has more than {exponent} decimals for {currency}")
    return minor


def from_minor(minor: int, currency: str) -> Decimal:
    """Convert integer minor units of `currency` back to a `Decimal`."""
    return Decimal(minor).scaleb(-_exponent(currency))


def format_minor(minor: int, currency: str) -> str:
    """Render minor units with thousands separators, such as `-1,234.56`."""
    return f"{from_minor(minor, currency):,.{_exponent(currency)}f}"


def account_sign(
    account_type: str, value: Decimal, convention: SignConvention
) -> Decimal:
    """Sign `value` from the account's point of view: money out is negative.

    `convention` is `flipped` when the issuer reports money out as positive.
    The rule is currently the same for every `account_type`.
    """
    return -value if convention == "flipped" else value
