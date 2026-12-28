"""A merchant's default category, from its own value or its MCC."""

import re

from spendlens_api.db.models import Merchant
from spendlens_api.ledger.merchants import default_category, read_mcc_map
from spendlens_api.ledger.taxonomy import read_taxonomy

CATEGORY_IDS = {entry.slug: number for number, entry in enumerate(read_taxonomy(), 1)}
GROCERY_MCC = "5411"


def merchant(**values: object) -> Merchant:
    return Merchant(canonical_name="MADE UP", **values)


def test_mcc_map_targets_exist_in_seeded_taxonomy():
    children = {entry.slug for entry in read_taxonomy() if entry.parent_slug}
    assert set(read_mcc_map().values()) <= children


def test_mcc_map_keys_are_four_digit_codes():
    assert read_mcc_map()
    assert all(re.fullmatch(r"[0-9]{4}", code) for code in read_mcc_map())


def test_default_category_prefers_merchant_value_over_mcc():
    found = merchant(default_category_id=999, mcc=GROCERY_MCC)
    assert default_category(found, CATEGORY_IDS) == 999


def test_default_category_falls_back_to_mcc_map():
    found = merchant(mcc=GROCERY_MCC)
    assert default_category(found, CATEGORY_IDS) == CATEGORY_IDS["food/groceries"]


def test_default_category_is_none_without_merchant_value_or_mcc():
    assert default_category(merchant(), CATEGORY_IDS) is None


def test_unmapped_mcc_gives_none():
    assert default_category(merchant(mcc="0000"), CATEGORY_IDS) is None
