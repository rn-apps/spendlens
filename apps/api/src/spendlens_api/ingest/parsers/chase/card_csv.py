"""Chase's credit card activity export."""

from __future__ import annotations

from spendlens_api.ingest.base import ParserKey, RawRow, register
from spendlens_api.ingest.normalize import parse_date
from spendlens_api.ingest.parsers.chase.common import ISSUER, make_row
from spendlens_api.ingest.readers.csv import CsvParser, parse_amount

_TYPES = {
    "Sale": "purchase",
    "Return": "refund",
    "Payment": "card_payment",
    "Fee": "fee",
    "Adjustment": "adjustment",
    "Interest": "interest",
    "Cash Advance": "cash_advance",
}
_CATEGORIES = {
    "Food & Drink": "food/restaurants",
    "Groceries": "food/groceries",
    "Travel": "travel/other-travel",
    "Bills & Utilities": "utilities/other-utilities",
    "Shopping": "shopping/general",
    "Health & Wellness": "health/medical",
    "Home": "home/furnishings",
    "Gas": "transport/fuel",
    "Fees & Adjustments": "fees/bank-fees",
    "Entertainment": "entertainment/events",
    "Gifts & Donations": "gifts/donations",
    "Professional Services": "services/professional",
    "Automotive": "transport/car-maintenance",
    "Personal": "personal/personal-care",
    "Education": "education/courses",
}


class ChaseCardCsvParser(CsvParser):
    """Reads the card export, whose amounts are already signed."""

    key = ParserKey(ISSUER, "credit_card", "csv")
    version = "1"
    required_columns = (
        "Transaction Date",
        "Post Date",
        "Description",
        "Category",
        "Type",
        "Amount",
    )

    def to_row(self, row_number: int, columns: dict[str, str]) -> RawRow:
        """The row for one line."""
        return make_row(
            str(row_number),
            columns,
            parse_amount(columns["Amount"]),
            columns["Description"],
            _TYPES.get(columns["Type"], "other"),
            txn_date=parse_date(columns["Transaction Date"], ["%m/%d/%Y"]),
            posting_date=parse_date(columns["Post Date"], ["%m/%d/%Y"]),
            category_hint=_CATEGORIES.get(columns["Category"]),
        )


register(ChaseCardCsvParser())
