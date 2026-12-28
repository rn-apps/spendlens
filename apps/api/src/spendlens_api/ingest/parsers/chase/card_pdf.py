"""Chase's credit card statement."""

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
    make_row,
    minor_of,
    tidy_lines,
)
from spendlens_api.ingest.readers.pdf import (
    PdfStatementParser,
    PdfText,
    infer_year,
)
from spendlens_api.money import from_minor

# Each summary field and the labels it has been printed under.
_LABELS = {
    "opening_balance": r"Previous Balance",
    "payments_credits": r"Payment, Credits|Payments and Credits",
    "purchases": r"Purchases, Cash, Debits|Purchases",
    "cash_advances": r"Cash Advances",
    "balance_transfers": r"alance Transfers",
    "overdrafts": r"Overdrafts",
    "fees": r"Fees Charged",
    "interest": r"Interest Charged",
    "finance_charges": r"Finance Charges",
    "closing_balance": r"New Balance",
}
# Older statements print the dates on a line of their own.
_PERIOD = re.compile(
    r"(?:Opening/Closing Date |^)(\d\d/\d\d/\d\d) ?- ?(\d\d/\d\d/\d\d)"
)
_SECTIONS = {
    "PAYMENTS AND OTHER CREDITS": "credits",
    "PURCHASE": "purchase",
    "PURCHASES": "purchase",
    "CASH ADVANCES": "cash_advance",
    "BALANCE TRANSFERS": "other",
    "FEES CHARGED": "fee",
    "INTEREST CHARGED": "interest",
}
_ROW = re.compile(rf"(\d\d)/(\d\d) (.+?) ({PRINTED_AMOUNT})$")
_END = re.compile(
    r"Totals Year-to-Date|TOTAL (?:FEES|INTEREST) FOR THIS PERIOD|INTEREST CHARGES",
    re.IGNORECASE,
)
_EXCHANGE = re.compile(r"([\d,]*\.\d+) ?[Xx] ?[\d,.]+ ?\(EXCHG RATE\)")
_CURRENCY_LINE = re.compile(r"\d\d/\d\d ([A-Z][A-Z .]+)$")
_CURRENCIES = {
    "EURO": "EUR",
    "POUND STERLING": "GBP",
    "BRITISH POUND": "GBP",
    "INDIAN RUPEE": "INR",
    "CANADIAN DOLLAR": "CAD",
    "AUSTRALIAN DOLLAR": "AUD",
    "NEW ZEALAND DOLLAR": "NZD",
    "SINGAPORE DOLLAR": "SGD",
    "HONG KONG DOLLAR": "HKD",
    "SWISS FRANC": "CHF",
    "YEN": "JPY",
    "JAPANESE YEN": "JPY",
    "YUAN RENMINBI": "CNY",
    "MEXICAN PESO": "MXN",
    "BAHT": "THB",
    "UAE DIRHAM": "AED",
    "U.A.E. DIRHAM": "AED",
}


def _credit_type(description: str) -> str:
    text = description.upper()
    if ("PAYMENT" in text and "THANK YOU" in text) or "AUTOMATIC PAYMENT" in text:
        return "card_payment"
    if re.search(r"CREDIT|CASHBACK|CASH BACK|REDEMPTION", text):
        return "adjustment"
    return "refund"


def _type_of(section: str | None, description: str, printed: Decimal) -> str:
    text = description.upper()
    if printed < 0:
        return _credit_type(description)
    if "ANNUAL" in text and "FEE" in text:
        return "fee"
    if section and section != "credits":
        return section
    if "INTEREST CHARGE" in text:
        return "interest"
    if re.search(r"\bFEE\b", text):
        return "fee"
    if "CASH ADVANCE" in text:
        return "cash_advance"
    return "purchase"


def _original(detail: list[str]) -> tuple[Decimal | None, str | None]:
    """The foreign amount and currency printed under a purchase."""
    for index, line in enumerate(detail):
        if match := _EXCHANGE.search(line):
            name = _CURRENCY_LINE.match(detail[index - 1]) if index else None
            code = _CURRENCIES.get(name[1].strip()) if name else None
            if code:
                return amount_of(match[1] if "." in match[1] else "0"), code
    return None, None


class ChaseCardPdfParser(PdfStatementParser):
    """Reads a card statement. Printed charges are positive, so they flip."""

    key = ParserKey(ISSUER, "credit_card", "pdf")
    version = "1"

    def read_summary(self, text: PdfText) -> StatementSummary | None:
        """The account summary box."""
        # A stray backtick can fall anywhere inside a label.
        text = PdfText.from_lines(
            [
                [line.replace("`", "") for line in page]
                for page in tidy_lines(text).pages
            ]
        )
        period = text.search(_PERIOD.pattern)
        number = account_last4(text)
        fields: dict[str, int] = {}
        for name, label in _LABELS.items():
            # The first line that has the label directly followed by an amount.
            if match := text.search(rf"(?:{label}) ?({PRINTED_AMOUNT})"):
                fields[name] = minor_of(match[1])
        if not (period and number and "closing_balance" in fields):
            return None
        if "opening_balance" not in fields:
            return None
        if "payments_credits" in fields:
            fields["payments_credits"] = abs(fields["payments_credits"])
        extra: dict[str, int | str] = {}
        if "overdrafts" in fields:
            extra["overdrafts"] = fields.pop("overdrafts")
        if "finance_charges" in fields:
            fields["interest"] = fields.pop("finance_charges")
            extra["finance_charges"] = fields["interest"]
        start, end = (parse_date(period[i], ["%m/%d/%y"]) for i in (1, 2))
        return StatementSummary(number, start, end, fields, extra)

    def read_rows(self, text: PdfText, summary: StatementSummary) -> list[RawRow]:
        """The activity rows, with the lines printed under each."""
        rows: list[RawRow] = []
        section: str | None = None
        for page_number, page in enumerate(tidy_lines(text).pages, start=1):
            current: tuple[str, str | None, date, re.Match[str]] | None = None
            detail: list[str] = []
            for line_number, line in enumerate(page, start=1):
                found = _ROW.match(line)
                heading = re.sub(
                    r" \(CONTINUED\)$", "", line, flags=re.IGNORECASE
                ).upper()
                if found or heading in _SECTIONS or _END.search(line):
                    if current:
                        rows.append(self._row(current, detail))
                    current, detail = None, []
                    section = _SECTIONS.get(heading, section)
                if found:
                    day = infer_year(
                        int(found[1]),
                        int(found[2]),
                        summary.period_start,
                        summary.period_end,
                    )
                    current = (f"{page_number}:{line_number}", section, day, found)
                elif current:
                    detail.append(line)
            if current:
                # Nothing closed the last row, so what follows is page furniture.
                rows.append(self._row(current, _foreign_only(detail)))
        # Older statements total a finance charge without listing it.
        charge = summary.extra.get("finance_charges")
        if charge and not any(row.transaction_type == "interest" for row in rows):
            rows.append(_finance_charge(int(charge), summary.period_end))
        return rows

    def _row(
        self,
        current: tuple[str, str | None, date, re.Match[str]],
        detail: list[str],
    ) -> RawRow:
        row_ref, section, day, found = current
        description, printed = found[3], amount_of(found[4])
        columns = {
            "date": f"{found[1]}/{found[2]}",
            "description": description,
            "amount": found[4],
        }
        if section:
            columns["section"] = section
        if detail:
            columns["detail"] = "\n".join(detail)
        original, currency = _original(detail)
        if original is not None and printed > 0:
            original = -original
        return make_row(
            row_ref,
            columns,
            -printed,
            description,
            _type_of(section, description, printed),
            txn_date=day,
            original_amount=original,
            original_currency=currency,
        )


def _finance_charge(cents: int, day: date) -> RawRow:
    return make_row(
        "summary",
        {"description": "FINANCE CHARGES"},
        -from_minor(cents, "USD"),
        "FINANCE CHARGES",
        "interest",
        txn_date=day,
    )


def _foreign_only(detail: list[str]) -> list[str]:
    """The lines up to the exchange rate, or none if there is no such line."""
    for index, line in enumerate(detail):
        if _EXCHANGE.search(line):
            return detail[: index + 1]
    return []


register(ChaseCardPdfParser())
