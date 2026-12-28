from datetime import date
from decimal import Decimal

import pytest

from spendlens_api.ingest.base import RawRow
from spendlens_api.ingest.normalize import (
    clean_merchant,
    last4,
    normalize_rows,
    parse_date,
    redact_account_numbers,
)


def make_row(
    description: str = "Coffee Shop",
    amount: str = "-1.00",
    pending: bool = False,
    merchant_text: str | None = None,
) -> RawRow:
    return RawRow(
        row_ref="1",
        columns={},
        txn_date=date(2026, 1, 2),
        posting_date=None,
        amount=Decimal(amount),
        description=description,
        issuer_txn_id=None,
        pending=pending,
        transaction_type="other",
        original_amount=None,
        original_currency=None,
        merchant_text=merchant_text,
    )


def test_parse_date_uses_first_matching_format():
    assert parse_date("03/04/2026", ["%d/%m/%Y"]) == date(2026, 4, 3)
    assert parse_date("03/04/2026", ["%m/%d/%Y"]) == date(2026, 3, 4)
    assert parse_date("03/04/2026", ["%Y-%m-%d", "%m/%d/%Y"]) == date(2026, 3, 4)


def test_parse_date_no_format_matches_raises():
    with pytest.raises(ValueError, match="03/04/2026"):
        parse_date("03/04/2026", ["%Y-%m-%d"])


def test_clean_merchant_collapses_whitespace_and_case():
    assert clean_merchant("  Coffee   Shop ") == "COFFEE SHOP"


def test_clean_merchant_applies_nfkc():
    assert clean_merchant("ｃａｆｅ") == "CAFE"


def test_clean_merchant_strips_trailing_references():
    assert clean_merchant("Coffee Shop #12345") == "COFFEE SHOP"
    assert clean_merchant("STORE 99 5551234") == "STORE 99"
    assert clean_merchant("SHOP #12 98765") == "SHOP"


def test_clean_merchant_keeps_short_numbers():
    assert clean_merchant("7 ELEVEN") == "7 ELEVEN"
    assert clean_merchant("STORE 123") == "STORE 123"


def test_last4_returns_last_four_digits():
    assert last4("1234-5678-9012-3456") == "3456"
    with pytest.raises(ValueError, match="four digits"):
        last4("12")


def test_redact_account_numbers_masks_long_digit_runs():
    assert redact_account_numbers("PAY 123456789012") == "PAY ****9012"
    assert redact_account_numbers("ZIP 12345") == "ZIP 12345"
    assert redact_account_numbers("ID123456789X") == "ID****6789X"
    assert redact_account_numbers("1" * 20) == "1" * 20


def test_normalize_rows_skips_pending():
    rows = [make_row(), make_row(pending=True), make_row()]

    normalized, skipped_pending = normalize_rows(rows, "USD")

    assert len(normalized) == 2
    assert skipped_pending == 1


def test_normalize_rows_converts_amount_to_minor_units():
    row = make_row(amount="-12.34")

    [normalized], _ = normalize_rows([row], "USD")

    assert normalized.amount_minor == -1234
    assert normalized.currency == "USD"
    assert normalized.row is row


def test_normalize_rows_keeps_description_redacted():
    row = make_row(description="Transfer to 1234567890123456")

    [normalized], _ = normalize_rows([row], "USD")

    assert normalized.description == "Transfer to ****3456"
    assert normalized.merchant == "TRANSFER TO ****3456"
    assert normalized.match_text == "TRANSFER TO ****3456"


def test_normalize_rows_prefers_merchant_text_for_merchant_only():
    row = make_row(
        description="POS 0001 COFFEE SHOP #4411",
        merchant_text="Coffee Shop 123456789012",
    )

    [normalized], _ = normalize_rows([row], "USD")

    assert normalized.merchant == "COFFEE SHOP ****9012"
    assert normalized.match_text == "POS 0001 COFFEE SHOP"
