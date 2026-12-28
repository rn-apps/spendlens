"""Resolving a normalised string to an alias, and naming a new merchant."""

import pytest

from spendlens_api.ledger.merchants import Alias, canonical_name, resolve_alias


def alias(alias_id: int, pattern: str, pattern_type: str = "prefix") -> Alias:
    return Alias(alias_id, alias_id * 10, pattern, pattern_type)


def test_exact_alias_beats_prefix_and_contains():
    aliases = [
        alias(1, "ACME STORE", "contains"),
        alias(2, "ACME STORE", "prefix"),
        alias(3, "ACME STORE", "exact"),
    ]
    assert resolve_alias("ACME STORE", aliases) == aliases[2]
    assert resolve_alias("ACME STORE 2", aliases) == aliases[1]


def test_longer_prefix_beats_shorter_prefix():
    aliases = [alias(1, "ACME"), alias(2, "ACME STORE")]
    assert resolve_alias("ACME STORE TOWN", aliases) == aliases[1]


def test_equal_length_tie_goes_to_lower_alias_id():
    aliases = [alias(2, "STORE", "contains"), alias(1, "ACME ", "contains")]
    assert resolve_alias("ACME STORE", aliases) == aliases[1]


def test_alias_match_is_case_insensitive_on_normalised_input():
    aliases = [alias(1, "ACME STORE", "exact")]
    assert resolve_alias("Acme Store", aliases) == aliases[0]


def test_no_alias_matches_returns_none():
    assert resolve_alias("OTHER PLACE", [alias(1, "ACME")]) is None


@pytest.mark.parametrize(
    ("normalised", "expected"),
    [
        ("TST* MADE UP DINER", "MADE UP DINER"),
        ("SQ *MADE UP DINER", "MADE UP DINER"),
        ("SP MADE UP GOODS", "MADE UP GOODS"),
        ("PY *MADE UP CLUB", "MADE UP CLUB"),
        ("CTLP*MADE UP VENDING", "MADE UP VENDING"),
        ("DD *MADEUPPIZZA", "MADEUPPIZZA"),
        ("PAYPAL *MADEUPSHOP", "MADEUPSHOP"),
        ("CORNER MARKET SPRINGFIELD CA", "CORNER MARKET"),
        ("MADEUP.COM 800-555-0100", "MADEUP.COM"),
        ("MADEUP.COM 800-555-0100 CA", "MADEUP.COM"),
        ("MADE UP COFFEE #502", "MADE UP COFFEE"),
        ("MADE UP COFFEE #502 SPRINGFIELD CA", "MADE UP COFFEE"),
        ("ACME CA", "ACME CA"),
        ("SPA WORLD", "SPA WORLD"),
        ("#502", "#502"),
    ],
)
def test_canonical_name(normalised: str, expected: str):
    assert canonical_name(normalised) == expected


@pytest.mark.parametrize(
    ("normalised", "expected"),
    [
        ("MADE UP STORE ****1234", "MADE UP STORE"),
        ("MADE UP ****1234 STORE", "MADE UP STORE"),
        ("MADE UP STORE XXXXX1234", "MADE UP STORE"),
        ("MADE UP OIL 5744", "MADE UP OIL"),
        ("MADE UP CO 12AB34 990011", "MADE UP CO"),
        ("MADE UP POWER WEB PMTS", "MADE UP POWER"),
        ("MADE UP POWER AUTOPAY", "MADE UP POWER"),
        ("MADE UP POWER AUTO PAY", "MADE UP POWER"),
        ("MADE UP POWER ACH TRAN", "MADE UP POWER"),
        ("MADE UP POWER AUTOPAY 990011 WEB PMTS", "MADE UP POWER"),
        ("AUTOPAY", "AUTOPAY"),
        ("WEB PMTS", "WEB PMTS"),
        ("7-ELEVEN", "7-ELEVEN"),
        ("12 34", "12 34"),
    ],
)
def test_canonical_name_drops_references_and_payment_words(
    normalised: str, expected: str
):
    assert canonical_name(normalised) == expected
