"""What Chase's parsers share: amounts, dates and how rows are typed."""

from __future__ import annotations

import re
from decimal import Decimal

from spendlens_api.ingest.base import RawRow
from spendlens_api.ingest.normalize import last4
from spendlens_api.ingest.readers.csv import parse_amount
from spendlens_api.ingest.readers.pdf import PdfText
from spendlens_api.money import to_minor

ISSUER = "chase"

# An amount as a statement prints it: `$1,000.00`, `-.45`, `+$5.00` or `- 40.00`.
PRINTED_AMOUNT = r"[+-]? ?\$? ?-?(?:\d{1,3}(?:,\d{3})+|\d*)\.\d{2}"

_NOISE = re.compile(
    r"\b(?:PPD|Web|POS) ID: *\S+|\bCard \d{4}\b|\bTransaction#: *\S+", re.IGNORECASE
)
_CARD_PURCHASE = re.compile(
    r"^(?:recurring )?card purchase(?: with pin| return)? +(?:\d\d/\d\d )?",
    re.IGNORECASE,
)


def amount_of(text: str) -> Decimal:
    """Parse a printed amount, keeping its printed sign."""
    compact = text.replace(" ", "").replace("+", "")
    sign = "-" if "-" in compact else ""
    digits = compact.replace("-", "").replace("$", "")
    return parse_amount(sign + ("0" + digits if digits.startswith(".") else digits))


def minor_of(text: str) -> int:
    """A printed amount in cents."""
    return to_minor(amount_of(text), "USD")


def tidy_lines(text: PdfText) -> PdfText:
    """The same pages with runs of whitespace collapsed to one space."""
    return PdfText.from_lines(
        [[" ".join(line.split()) for line in page] for page in text.pages]
    )


def account_last4(text: PdfText) -> str | None:
    """The last four digits of the statement's account number, if it has one.

    Some statements print the number on a line of its own instead of after
    the `Account Number:` label.
    """
    match = text.search(
        r"(?i:account number): ?((?:[\dXx*-]+ ?)*\d{4})"
    ) or text.search(r"^(\d{15})$")
    return last4(match[1]) if match else None


def _strip_references(text: str, mixed_only: bool = True) -> str:
    tokens = text.split()
    while tokens and re.search(r"\d", tokens[-1]):
        if mixed_only and not re.search(r"[A-Za-z]", tokens[-1]):
            break
        tokens.pop()
    return " ".join(tokens)


def _merchant(description: str) -> str:
    text = " ".join(_NOISE.sub(" ", description).split())
    return _strip_references(_CARD_PURCHASE.sub("", text)) or description


# Checked in this order; the first match decides.
_INCOME = re.compile(r"payroll|direct dep|salary", re.IGNORECASE)
_INTEREST = re.compile(r"interest payment", re.IGNORECASE)
_ZELLE = re.compile(r"zelle (?:payment|transfer) (?:from|to) (.+)", re.IGNORECASE)
_CARD_PAYMENT = re.compile(
    r"crd autopay|crcardpmt|card online payment|credit crd|epay"
    r"|payment to chase card|chase autopay",
    re.IGNORECASE,
)
# Another issuer's card, paid from checking. Only debits are read this way.
_OTHER_CARD_PAYMENT = re.compile(
    r"e-payment|ccpymt|applecard|gsbank payment|amex epayment|american express ach"
    r"|citi autopay|citi card online|capital one crcardpmt|barclaycard us"
    r"|synchrony(?=.*payment)|payment(?=.*synchrony)"
    r"|bk of amer(?=.*(?:\bvisa\b|\bmc\b|card))",
    re.IGNORECASE,
)
_TRANSFER = re.compile(
    r"online transfer|transfer (?:to|from)\b|xoom|real ?time payment|\bwire\b"
    # Money sent to a broker, a remittance service or another bank.
    r"|quickpay|robinhood|coinbase|remitly|money2india|etransfer|webxfr"
    r"|bank transfer|edi paymts|^(?:\d\d/\d\d )?withdrawal\b",
    re.IGNORECASE,
)
_ATM_CASH = re.compile(r"atm withdraw|atm cash", re.IGNORECASE)
_FEE = re.compile(r"service fee|overdraft|atm fee|non-chase atm", re.IGNORECASE)
_AS_PRINTED = re.compile(
    r"\bcheck #? ?\d+\b|\bdeposit\b|remote online deposit", re.IGNORECASE
)
_CARD_CREDIT = re.compile(
    r"\bpos\b|card purchase|purchase return|debit card", re.IGNORECASE
)


def classify_checking(description: str, amount: Decimal) -> tuple[str, str]:
    """The transaction type and merchant text of a checking row."""
    if match := _INCOME.search(description):
        before = description[: match.start()].strip()
        return "income", before or _merchant(description)
    if amount > 0 and _INTEREST.search(description):
        return "income", "Interest"
    if match := _ZELLE.search(description):
        return "transfer", f"Zelle {_strip_references(match[1], mixed_only=False)}"
    if match := _CARD_PAYMENT.search(description) or (
        amount < 0 and _OTHER_CARD_PAYMENT.search(description)
    ):
        if "chase" in description.lower():
            return "card_payment", "Chase"
        return "card_payment", description[: match.start()].strip() or description
    if _TRANSFER.search(description):
        party = re.split(
            r"\b(?:to|from)\b", description, maxsplit=1, flags=re.IGNORECASE
        )[-1]
        return "transfer", _merchant(party.strip())
    if _ATM_CASH.search(description):
        return "transfer", "ATM withdrawal"
    if _FEE.search(description):
        return "fee", "Chase fee"
    if _AS_PRINTED.search(description):
        return "other", description
    if amount < 0:
        return "purchase", _merchant(description)
    kind = "refund" if _CARD_CREDIT.search(description) else "other"
    return kind, _merchant(description)


def make_row(
    row_ref: str,
    columns: dict[str, str],
    amount: Decimal,
    description: str,
    transaction_type: str,
    **changes: object,
) -> RawRow:
    """A posted `RawRow`; `changes` sets the dates and any optional field."""
    values: dict[str, object] = {
        "txn_date": None,
        "posting_date": None,
        "issuer_txn_id": None,
        "pending": False,
        "original_amount": None,
        "original_currency": None,
    }
    return RawRow(
        row_ref=row_ref,
        columns=columns,
        amount=amount,
        description=description,
        transaction_type=transaction_type,
        **(values | changes),  # pyright: ignore[reportArgumentType] - field names vary
    )
