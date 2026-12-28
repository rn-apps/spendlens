"""Normalization every row passes through before it reaches the ledger."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from spendlens_api.ingest.base import RawRow
from spendlens_api.money import to_minor

_REFERENCE = re.compile(r"#\d+|\d{4,}")
_ACCOUNT_NUMBER = re.compile(r"(?<!\d)\d{9,19}(?!\d)")


@dataclass(frozen=True)
class NormalizedRow:
    """A posted row ready for the ledger.

    `merchant` is for display and may follow a parser's cleaner merchant string.
    `match_text` always comes from the description, so it is safe to fingerprint.
    None of the three strings holds an unbroken account number.
    """

    row: RawRow
    amount_minor: int
    currency: str
    merchant: str
    match_text: str
    description: str


def parse_date(text: str, formats: Sequence[str]) -> date:
    """Parse `text` with the first of the `strptime` formats that fits.

    Raises `ValueError` if none does.
    """
    for date_format in formats:
        try:
            return datetime.strptime(text, date_format).date()
        except ValueError:
            continue
    raise ValueError(f"date {text!r} matches none of {list(formats)}")


def clean_merchant(description: str) -> str:
    """Upper-case, single-spaced text without trailing reference numbers."""
    tokens = unicodedata.normalize("NFKC", description).upper().split()
    while tokens and _REFERENCE.fullmatch(tokens[-1]):
        tokens.pop()
    return " ".join(tokens)


def last4(value: str) -> str:
    """The last four digits in `value`. Raises `ValueError` if it has fewer."""
    digits = "".join(re.findall(r"\d", value))
    if len(digits) < 4:
        raise ValueError("value holds fewer than four digits")
    return digits[-4:]


def redact_account_numbers(text: str) -> str:
    """Mask every run of 9 to 19 digits down to its last four."""
    return _ACCOUNT_NUMBER.sub(lambda match: f"****{match[0][-4:]}", text)


def normalize_rows(
    rows: Iterable[RawRow], currency: str
) -> tuple[list[NormalizedRow], int]:
    """Normalize the posted rows and count the pending ones left out."""
    normalized: list[NormalizedRow] = []
    skipped_pending = 0
    for row in rows:
        if row.pending:
            skipped_pending += 1
            continue
        description = redact_account_numbers(row.description)
        merchant = redact_account_numbers(row.merchant_text or row.description)
        normalized.append(
            NormalizedRow(
                row=row,
                amount_minor=to_minor(row.amount, currency),
                currency=currency,
                merchant=clean_merchant(merchant),
                match_text=clean_merchant(description),
                description=description,
            )
        )
    return normalized, skipped_pending
