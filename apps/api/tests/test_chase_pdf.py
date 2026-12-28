import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from spendlens_api.ingest.base import ParseResult, ParserKey, get_parser
from spendlens_api.ingest.normalize import normalize_rows
from spendlens_api.ingest.parsers import chase  # noqa: F401 - registers the parsers
from spendlens_api.ingest.readers.pdf import PdfStatementParser, PdfText

FIXTURES = Path(__file__).parent / "fixtures" / "chase"
ACCOUNTS = {"card": "credit_card", "checking": "checking"}


def parser(account: str) -> PdfStatementParser:
    found = get_parser(ParserKey("chase", ACCOUNTS[account], "pdf"))
    assert isinstance(found, PdfStatementParser)
    return found


def pages(account: str) -> list[list[str]]:
    text = (FIXTURES / f"{account}-2026-10.pdf.txt").read_text()
    return [page.splitlines() for page in text.split("\f")]


def expected(account: str) -> dict[str, dict[str, object]]:
    return json.loads((FIXTURES / f"{account}-2026-10.expected.json").read_text())


def parse(account: str, lines: list[list[str]] | None = None) -> ParseResult:
    text = PdfText.from_lines(pages(account) if lines is None else lines)
    reader = parser(account)
    summary = reader.read_summary(text)
    if summary is None:
        return ParseResult([], None)
    return ParseResult(reader.read_rows(text, summary), summary)


def build_pdf(document: list[list[str]]) -> bytes:
    """A minimal PDF with one line of Helvetica text per entry."""
    objects = {
        1: "<< /Type /Catalog /Pages 2 0 R >>",
        3: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    kids: list[str] = []
    for number, lines in enumerate(document):
        page_id, content_id = 4 + 2 * number, 5 + 2 * number
        kids.append(f"{page_id} 0 R")
        escaped = (
            line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            for line in lines
        )
        stream = "".join(
            f"BT /F1 9 Tf 36 {760 - 14 * index} Td ({line}) Tj ET\n"
            for index, line in enumerate(escaped)
        )
        objects[page_id] = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        )
        objects[content_id] = f"<< /Length {len(stream)} >>\nstream\n{stream}endstream"
    objects[2] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"

    body = b"%PDF-1.4\n"
    offsets: list[int] = []
    for number in sorted(objects):
        offsets.append(len(body))
        body += f"{number} 0 obj\n{objects[number]}\nendobj\n".encode("ascii")
    xref = f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    xref += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    trailer = f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
    return body + f"{xref}{trailer}startxref\n{len(body)}\n%%EOF\n".encode("ascii")


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_pdf_summary_matches_expected(account: str):
    summary = parse(account).summary

    assert summary is not None
    wanted = {
        name: value
        for name, value in expected(account)["summary"].items()
        if name not in ("account_last4", "period_start", "period_end")
    }
    assert summary.fields == wanted


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_pdf_summary_period_and_last4(account: str):
    summary = parse(account).summary
    wanted = expected(account)["summary"]

    assert summary is not None
    assert summary.account_last4 == wanted["account_last4"]
    assert summary.period_start.isoformat() == wanted["period_start"]
    assert summary.period_end.isoformat() == wanted["period_end"]


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_pdf_row_count_and_sums_match_expected(account: str):
    rows = normalize_rows(parse(account).rows, "USD")[0]
    amounts = [row.amount_minor for row in rows]
    wanted = expected(account)["pdf"]

    assert len(amounts) == wanted["row_count"]
    assert -sum(a for a in amounts if a < 0) == wanted["debit_sum_minor"]
    assert sum(a for a in amounts if a > 0) == wanted["credit_sum_minor"]


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_pdf_rows_net_to_balance_change(account: str):
    result = parse(account)
    assert result.summary is not None
    fields = result.summary.fields
    change = Decimal(fields["closing_balance"] - fields["opening_balance"]) / 100

    total = sum(row.amount for row in result.rows)

    assert total == (-change if account == "card" else change)


@pytest.mark.parametrize(
    ("account", "old_period", "new_period"),
    [
        ("card", "09/17/26 - 10/16/26", "01/01/27 - 01/31/27"),
        (
            "checking",
            "September 24, 2026 through October 23, 2026",
            "January 1, 2027through January 29, 2027",
        ),
    ],
)
def test_chase_pdf_rows_across_new_year_get_prior_year(
    account: str, old_period: str, new_period: str
):
    moved = [
        [
            line.replace(old_period, new_period)
            .replace("09/", "12/")
            .replace("10/", "01/")
            for line in page
        ]
        for page in pages(account)
    ]
    if account == "card":
        moved[0] = [
            line.replace("01/01/27 - 01/31/27", new_period) for line in moved[0]
        ]

    rows = parse(account, moved).rows
    days = [row.txn_date or row.posting_date for row in rows]

    assert {day.year for day in days if day and day.month == 12} == {2026}
    assert {day.year for day in days if day and day.month == 1} == {2027}


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_pdf_without_summary_box_returns_empty_result(account: str):
    result = parser(account).parse(build_pdf([["Nothing to see"]]))

    assert result == ParseResult([], None)


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_pdf_text_with_extra_whitespace_still_parses(account: str):
    spaced = [
        [f"  {line.replace(' ', '  ')} " for line in page] + ["   "]
        for page in pages(account)
    ]

    assert parse(account, spaced) == parse(account)


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_pdf_parses_a_built_pdf(account: str):
    result = parser(account).parse(build_pdf(pages(account)))

    assert result == parse(account)
    assert len(result.rows) == expected(account)["pdf"]["row_count"]


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_pdf_parsers_are_registered(account: str):
    assert parser(account).name == f"chase-{ACCOUNTS[account]}-pdf"
    assert parser(account).version == ("2" if account == "card" else "3")


def test_chase_pdf_card_rows_carry_types_detail_and_original_amount():
    by_name = {row.description: row for row in parse("card").rows}
    hotel = by_name["HOTEL LUMIERE PARIS"]

    assert hotel.original_amount == Decimal("-48.00")
    assert hotel.original_currency == "EUR"
    assert "EXCHG RATE" in hotel.columns["detail"]
    assert by_name["SKYWAY AIR TICKET"].columns["detail"] == "101026 1 J SFO JFK"
    assert hotel.posting_date is None
    assert [row.transaction_type for row in by_name.values()] == [
        "refund",
        "adjustment",
        "card_payment",
        *["purchase"] * 4,
        "fee",
        "interest",
    ]


def test_chase_pdf_card_rows_without_headings_are_typed_by_sign_and_text():
    headings = {"PAYMENTS AND OTHER CREDITS", "PURCHASE", "FEES CHARGED"}
    bare = [
        [line for line in page if line not in headings | {"INTEREST CHARGED"}]
        for page in pages("card")
    ]

    assert [row.transaction_type for row in parse("card", bare).rows] == [
        row.transaction_type for row in parse("card").rows
    ]


def test_chase_pdf_checking_rows_wrap_and_print_posting_date_only():
    rows = parse("checking").rows
    by_name = {row.description: row for row in rows}

    assert all(row.txn_date is None for row in rows)
    assert "Zelle Payment To Person A Jpm99ab12" in by_name
    assert by_name["Check 1234"].amount == Decimal("-20.00")
    assert by_name["Check 1234"].posting_date == date(2026, 9, 28)


def test_chase_pdf_checking_old_transaction_detail_reads_only_checking():
    old = [
        [
            "June 01, 2009through June 30, 2009",
            "Account Number: 000000001234",
            "CHECKING SUMMARY",
            "Beginning Balance $100.00",
            "Deposits and Additions 50.00",
            "Electronic Withdrawals -20.00",
            "Ending Balance $130.00",
            "TRANSACTION DETAIL",
            "DATE DESCRIPTION AMOUNT BALANCE",
            "Beginning Balance $100.00",
            "06/02 ACME WIDGETS PAYROLL 50.00 150.00",
            "06/03 CITY POWER -20.00 130.00",
            "Ending Balance $130.00",
            "SAVINGS SUMMARY",
            "Beginning Balance $5.00",
            "TRANSACTION DETAIL",
            "06/04 Interest Payment 1.00 6.00",
        ]
    ]

    result = parse("checking", old)

    assert [row.amount for row in result.rows] == [
        Decimal("50.00"),
        Decimal("-20.00"),
    ]
    assert result.summary is not None
    assert result.summary.fields["closing_balance"] == 13000


def test_chase_pdf_checking_row_under_a_section_marker_is_read():
    overprinted = (
        "*end*depos0its and addit9ions /25 ACME WIDGETS PAYROLL PPD ID: 1234 $500.00"
    )
    lines = [
        [overprinted if line.startswith("09/25 ") else line for line in page]
        for page in pages("checking")
    ]

    rows = parse("checking", lines).rows

    assert rows[0].posting_date == date(2026, 9, 25)
    assert rows[0].amount == Decimal("500.00")


def test_chase_pdf_checking_skips_savings_detail_after_the_sections():
    savings = [["SAVINGS SUMMARY", "TRANSACTION DETAIL", "10/01 Interest 1.00 6.00"]]

    assert parse("checking", pages("checking") + savings).rows == parse("checking").rows


def test_chase_pdf_checking_without_account_number_still_has_a_summary():
    lines = [
        [line for line in page if not line.startswith("Account Number")]
        for page in pages("checking")
    ]

    summary = parse("checking", lines).summary

    assert summary is not None
    assert summary.account_last4 == ""


@pytest.mark.parametrize(
    "printed",
    ["1234 09/28 20.00", "1234 A NOTE # 99 09/28 $20.00", "1234 ^ 09/01 09/28 $20.00"],
)
def test_chase_pdf_checking_check_rows_take_the_date_paid(printed: str):
    lines = [
        [printed if line.startswith("1234 ^") else line for line in page]
        for page in pages("checking")
    ]

    row = {row.description: row for row in parse("checking", lines).rows}["Check 1234"]

    assert (row.posting_date, row.amount) == (date(2026, 9, 28), Decimal("-20.00"))


def test_chase_pdf_card_stray_character_inside_a_label_is_ignored():
    lines = [
        [line.replace("New Balance $", "N`ew Balance $") for line in page]
        for page in pages("card")
    ]

    assert parse("card", lines).summary == parse("card").summary


def test_chase_pdf_card_older_summary_prints_the_period_on_its_own_line():
    lines = [
        [line.replace("Opening/Closing Date ", "Statement Date:\n") for line in page]
        for page in pages("card")
    ]
    split = [[part for line in page for part in line.split("\n")] for page in lines]

    assert parse("card", split).summary == parse("card").summary


def test_chase_pdf_card_finance_charge_with_no_row_becomes_one():
    lines = [
        [
            line.replace("Interest Charged +$1.23", "Finance Charges +$1.23")
            for line in page
            if not line.startswith(("10/16 PURCHASE INTEREST", "INTEREST CHARGED"))
        ]
        for page in pages("card")
    ]

    result = parse("card", lines)
    charge = result.rows[-1]

    assert result.summary is not None
    assert result.summary.fields["interest"] == 123
    assert (charge.transaction_type, charge.amount) == ("interest", Decimal("-1.23"))
    assert charge.txn_date == date(2026, 10, 16)
    assert len(result.rows) == len(parse("card").rows)


def test_chase_pdf_checking_total_line_without_a_space_ends_the_row():
    lines = [
        [line.replace("Total Fees ", "TotalFees ") for line in page]
        for page in pages("checking")
    ]

    assert parse("checking", lines).rows == parse("checking").rows


def card_lines(changes: dict[str, list[str]]) -> list[list[str]]:
    """The card fixture with each line starting with a key swapped for its lines."""
    return [
        [
            new
            for line in page
            for new in next(
                (to for start, to in changes.items() if line.startswith(start)),
                [line],
            )
        ]
        for page in pages("card")
    ]


@pytest.mark.parametrize(
    "printed",
    ["Cash Advances 19.24%(v) $0.00 $0.00", "Cash Advances 19.245 $0.00 $0.00"],
)
def test_chase_pdf_card_rate_table_is_not_a_summary_figure(printed: str):
    lines = card_lines({"Cash Advances": [], "Purchases 19.99%": [printed]})

    summary = parse("card", lines).summary

    assert summary is not None
    assert "cash_advances" not in summary.fields


def test_chase_pdf_card_box_without_fee_or_interest_lines_takes_the_totals():
    lines = card_lines({"Fees Charged": [], "Interest Charged": []})

    summary = parse("card", lines).summary

    assert summary is not None
    assert (summary.fields["fees"], summary.fields["interest"]) == (9500, 123)


def test_chase_pdf_card_charge_takes_the_type_of_its_section():
    lines = card_lines({"09/18 ": ["09/18 GYM *AnnualFee 12.34"]})

    types = {row.description: row.transaction_type for row in parse("card", lines).rows}

    assert types["GYM *AnnualFee"] == "purchase"


@pytest.mark.parametrize(
    ("description", "kind"),
    [
        ("AGENT FEE 890 SOME TRAVEL", "purchase"),
        ("GYM *AnnualFee", "purchase"),
        ("CHOCOLATE FEE SHOP", "purchase"),
        ("ANNUAL MEMBERSHIP FEE", "fee"),
        ("LATE FEE", "fee"),
        ("LATE PAYMENT FEE", "fee"),
        ("OVERLIMIT FEE", "fee"),
        ("OVER LIMIT FEE", "fee"),
        ("FOREIGN TRANSACTION FEE", "fee"),
        ("CASH ADVANCE FEE", "fee"),
        ("BALANCE TRANSFER FEE", "fee"),
        ("RETURNED PAYMENT FEE", "fee"),
    ],
)
def test_chase_pdf_card_charge_with_no_section_is_a_fee_only_if_a_card_fee(
    description: str, kind: str
):
    headings = ["PAYMENTS AND OTHER CREDITS", "PURCHASE", "FEES CHARGED"]
    lines = card_lines(
        {heading: [] for heading in headings}
        | {"09/18 ": [f"09/18 {description} 12.34"]}
    )

    types = {row.description: row.transaction_type for row in parse("card", lines).rows}

    assert types[description] == kind


def test_chase_pdf_card_balance_transfer_rows_are_transfers():
    lines = card_lines(
        {
            "FEES CHARGED": [
                "BALANCE TRANSFERS",
                "09/30 SOME OLD CARD 50.00",
                "FEES CHARGED",
            ]
        }
    )

    types = {row.description: row.transaction_type for row in parse("card", lines).rows}

    assert types["SOME OLD CARD"] == "transfer"


def test_chase_pdf_card_purchases_that_include_cash_are_marked():
    lines = card_lines({"Purchases +": ["Purchases, Cash, Debits +$254.12"]})

    summary = parse("card", lines).summary
    plain = parse("card").summary

    assert summary is not None and plain is not None
    assert summary.fields["purchases"] == 25412
    assert summary.extra == {"purchases_include_cash": 1}
    assert "purchases_include_cash" not in plain.extra
