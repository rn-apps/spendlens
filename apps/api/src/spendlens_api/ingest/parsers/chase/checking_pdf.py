"""Chase's checking account statement."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from spendlens_api.ingest.base import ParserKey, RawRow, StatementSummary, register
from spendlens_api.ingest.normalize import parse_date
from spendlens_api.ingest.parsers.chase.common import (
    ISSUER,
    PRINTED_AMOUNT,
    account_last4,
    amount_of,
    classify_checking,
    make_row,
    minor_of,
    tidy_lines,
)
from spendlens_api.ingest.readers.pdf import (
    PdfStatementParser,
    PdfText,
    infer_year,
)

_PERIOD = re.compile(
    r"([A-Z][a-z]+ \d{1,2}, \d{4}) ?through ?([A-Z][a-z]+ \d{1,2}, \d{4})"
)
# Headings, upper case, and whether their rows add to the account.
_SECTIONS = {
    "DEPOSITS AND ADDITIONS": 1,
    "CHECKS PAID": -1,
    "ATM & DEBIT CARD WITHDRAWALS": -1,
    "ELECTRONIC WITHDRAWALS": -1,
    "OTHER WITHDRAWALS, FEES & CHARGES": -1,
    "FEES AND OTHER WITHDRAWALS": -1,
    "OTHER WITHDRAWALS": -1,
    "FEES": -1,
}
_WITHDRAWALS = (
    "Checks Paid",
    "ATM & Debit Card Withdrawals",
    "Electronic Withdrawals",
    "Other Withdrawals, Fees & Charges",
    "Fees and Other Withdrawals",
    "Other Withdrawals",
    "Fees",
)
_DETAIL = "TRANSACTION DETAIL"
_ROW = re.compile(rf"(\d\d)/(\d\d) (.+?) ?({PRINTED_AMOUNT})$")
_DETAIL_ROW = re.compile(rf"(\d\d)/(\d\d) (.+?) ({PRINTED_AMOUNT}) ({PRINTED_AMOUNT})$")
# The number, any marks or note, then the date paid: the last one on the line.
_CHECK = re.compile(rf"(\d+) (?:.* )?(\d\d)/(\d\d) ({PRINTED_AMOUNT})$")
# A section marker printed over a row leaves the row's two month digits among
# the marker's letters: `*end*depos1it2s /05 ...`.
_OVERPRINT = re.compile(
    r"^\*(?:start|end)\*[^\d/]*(\d)[^\d/]*(\d)[^/]*?/(\d\d) (?=\D)(.+)$"
)
# Lines that end a row's wrapped description.
# Older text can drop the space after `Total`, so its closing amount counts too.
_STOP = re.compile(
    r"\*(?:start|end)\*|Total(?:\b|\S.*\$[\d,]*\.\d\d$)|Ending Balance|DATE |CHECK NO",
    re.IGNORECASE,
)


class ChaseCheckingPdfParser(PdfStatementParser):
    """Reads a checking statement; the section gives each amount its sign."""

    key = ParserKey(ISSUER, "checking", "pdf")
    version = "1"

    def read_summary(self, text: PdfText) -> StatementSummary | None:
        """The checking summary. Lines it does not print count as zero.

        Some statements carry no account number in their text; `account_last4`
        is then empty.
        """
        text = tidy_lines(text)
        period = text.search(_PERIOD.pattern)
        number = account_last4(text)

        def amount(label: str) -> int | None:
            # A count of items can sit between the label and the amount.
            found = text.search(
                rf"^{re.escape(label)} (?:\d+ )?({PRINTED_AMOUNT})(?!\S)"
            )
            return minor_of(found[1]) if found else None

        opening, closing = amount("Beginning Balance"), amount("Ending Balance")
        if not period or opening is None or closing is None:
            return None
        fields = {
            "opening_balance": opening,
            "deposits": amount("Deposits and Additions") or 0,
            "withdrawals": sum(abs(amount(label) or 0) for label in _WITHDRAWALS),
            "closing_balance": closing,
        }
        start, end = (parse_date(period[i], ["%B %d, %Y"]) for i in (1, 2))
        return StatementSummary(number or "", start, end, fields, {})

    def read_rows(self, text: PdfText, summary: StatementSummary) -> list[RawRow]:
        """The rows of each section, or of the older transaction detail."""
        lines = [
            (f"{page_number}:{line_number}", _OVERPRINT.sub(r"\1\2/\3 \4", line))
            for page_number, page in enumerate(tidy_lines(text).pages, start=1)
            for line_number, line in enumerate(page, start=1)
        ]
        upper = [line.upper() for _, line in lines]
        detail = next(
            (i for i, line in enumerate(upper) if line.startswith(_DETAIL)), None
        )
        if detail is None:
            return self._section_rows(lines, summary)
        if any(line in _SECTIONS for line in upper[:detail]):
            # The detail that follows the sections is a savings account's.
            return self._section_rows(lines[:detail], summary)
        return self._detail_rows(lines, summary)

    def _detail_rows(
        self, lines: list[tuple[str, str]], summary: StatementSummary
    ) -> list[RawRow]:
        rows: list[RawRow] = []
        inside = False
        for row_ref, line in lines:
            if line.upper().startswith(_DETAIL):
                inside = True
            elif inside and line.startswith("Ending Balance"):
                # A savings account can follow; only the checking part is read.
                break
            elif inside and (found := _DETAIL_ROW.match(line)):
                day = _day(found[1], found[2], summary)
                rows.append(_row(row_ref, found[3], amount_of(found[4]), day))
        return rows

    def _section_rows(
        self, lines: list[tuple[str, str]], summary: StatementSummary
    ) -> list[RawRow]:
        rows: list[RawRow] = []
        sign, checks = 0, False
        current: tuple[str, str, Decimal, date] | None = None
        for row_ref, line in lines:
            if current and current[0].split(":")[0] != row_ref.split(":")[0]:
                # A page's furniture is not part of the row above it.
                rows.append(_row(*current))
                current = None
            heading = re.sub(r" \(CONTINUED\)$", "", line, flags=re.IGNORECASE).upper()
            check = _CHECK.match(line) if sign and checks else None
            found = _ROW.match(line) if sign else None
            if not (check or found or heading in _SECTIONS or _STOP.match(line)):
                if current:
                    current = (current[0], f"{current[1]} {line}", *current[2:])
                continue
            if current:
                rows.append(_row(*current))
                current = None
            if heading in _SECTIONS:
                sign, checks = _SECTIONS[heading], heading == "CHECKS PAID"
            elif line.startswith(("Total", "*end*", "Ending Balance")):
                sign = 0
            elif check and sign:
                day = _day(check[2], check[3], summary)
                amount = sign * abs(amount_of(check[4]))
                rows.append(_row(row_ref, f"Check {check[1]}", amount, day))
            elif found and sign:
                day = _day(found[1], found[2], summary)
                current = (row_ref, found[3], sign * amount_of(found[4]), day)
        if current:
            rows.append(_row(*current))
        return rows


def _day(month: str, day: str, summary: StatementSummary) -> date:
    return infer_year(int(month), int(day), summary.period_start, summary.period_end)


def _row(row_ref: str, description: str, amount: Decimal, day: date) -> RawRow:
    kind, merchant = classify_checking(description, amount)
    columns = {
        "date": f"{day:%m/%d}",
        "description": description,
        "amount": str(amount),
    }
    return make_row(
        row_ref,
        columns,
        amount,
        description,
        kind,
        posting_date=day,
        merchant_text=merchant,
    )


register(ChaseCheckingPdfParser())
