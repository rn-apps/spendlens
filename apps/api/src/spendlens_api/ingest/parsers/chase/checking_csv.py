"""Chase's checking account activity export."""

from __future__ import annotations

from spendlens_api.ingest.base import ParserKey, RawRow, register
from spendlens_api.ingest.normalize import parse_date
from spendlens_api.ingest.parsers.chase.common import (
    ISSUER,
    classify_checking,
    make_row,
)
from spendlens_api.ingest.readers.csv import CsvParser, parse_amount


def _is_number(text: str) -> bool:
    try:
        parse_amount(text)
    except ValueError:
        return False
    return True


class ChaseCheckingCsvParser(CsvParser):
    """Reads the checking export. A row with no running balance is pending."""

    key = ParserKey(ISSUER, "checking", "csv")
    version = "3"
    required_columns = ("Posting Date", "Description", "Amount", "Balance")

    def to_row(self, row_number: int, columns: dict[str, str]) -> RawRow:
        """The row for one line."""
        amount = parse_amount(columns["Amount"])
        kind, merchant = classify_checking(columns["Description"], amount)
        return make_row(
            str(row_number),
            columns,
            amount,
            columns["Description"],
            kind,
            posting_date=parse_date(columns["Posting Date"], ["%m/%d/%Y"]),
            pending=not _is_number(columns["Balance"]),
            merchant_text=merchant,
        )


register(ChaseCheckingCsvParser())
