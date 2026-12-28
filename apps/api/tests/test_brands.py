"""The packaged brands and words, and finding them in a merchant string."""

import pytest

from spendlens_api.ledger.merchants import (
    brand_category,
    find_brand,
    find_word,
    read_brands,
    read_words,
)
from spendlens_api.ledger.taxonomy import read_taxonomy


def patterns() -> list[str]:
    return [
        pattern
        for entry in (*read_brands(), *read_words())
        for pattern in entry.patterns
    ]


def test_every_category_exists_in_the_seeded_taxonomy():
    slugs = {entry.slug for entry in read_taxonomy() if entry.parent_slug}
    assert {entry.category for entry in (*read_brands(), *read_words())} <= slugs


def test_patterns_are_upper_case_and_unique():
    found = patterns()
    assert all(pattern == " ".join(pattern.upper().split()) for pattern in found)
    assert len(found) == len(set(found))


def test_brand_names_are_upper_case_and_unique():
    names = [brand.name for brand in read_brands()]
    assert all(name == name.upper() for name in names)
    assert len(names) == len(set(names))


def test_the_file_covers_the_widely_known_brands():
    assert len(read_brands()) >= 230


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("AMZN MKTP US", "AMAZON"),
        ("AMAZON MKTPL", "AMAZON"),
        ("WM SUPERCENTER", "WALMART"),
        ("WAL-MART", "WALMART"),
        ("DUNKIN", "DUNKIN"),
        ("COMED", "COMED"),
        ("T-MOBILE", "T-MOBILE"),
        ("TMOBILE", "T-MOBILE"),
        ("NORTH SHORE GAS", "NORTH SHORE GAS"),
        ("IL TOLLWAY", "ILLINOIS TOLLWAY"),
        ("CVS/PHARMACY", "CVS"),
        ("SHELL OIL 5744", "SHELL"),
        ("shell oil 5744", "SHELL"),
    ],
)
def test_statement_forms_find_their_brand(text: str, name: str):
    brand = find_brand(text)

    assert brand is not None
    assert brand.name == name


@pytest.mark.parametrize("text", ["GAPSTOW", "SINGAP", "ZELLE PERSON DELTA"])
def test_a_pattern_matches_on_word_boundaries_only(text: str):
    assert find_brand(text) is None


def test_the_longest_brand_pattern_wins():
    short, longer = find_brand("COSTCO WHSE"), find_brand("COSTCO GAS 12")

    assert short is not None
    assert longer is not None
    assert (short.category, longer.category) == ("food/groceries", "transport/fuel")


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("MADE UP PIZZA", "food/restaurants"),
        ("MADE UP CAR WASH", "transport/car-maintenance"),
        # The longer of two words wins.
        ("PIZZA SUPERMARKET", "food/groceries"),
        ("MADEUPPIZZA", None),
        ("MADE UP STORE", None),
    ],
)
def test_a_word_names_a_category(text: str, category: str | None):
    assert find_word(text) == category


def test_brand_category_is_by_canonical_name_only():
    assert brand_category("STARBUCKS") == "food/coffee"
    assert brand_category("STARBUCKS DOWNTOWN") is None
