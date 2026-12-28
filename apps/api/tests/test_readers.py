from datetime import date
from decimal import Decimal

import pytest

from spendlens_api.ingest.base import ParserKey, RawRow, StatementSummary
from spendlens_api.ingest.readers.csv import CsvParser, CsvTable, parse_amount
from spendlens_api.ingest.readers.pdf import PdfStatementParser, PdfText, infer_year


def make_pdf(*pages: list[str]) -> bytes:
    """A minimal PDF with one line of Helvetica text per entry."""
    font_id = 3
    objects = {
        1: "<< /Type /Catalog /Pages 2 0 R >>",
        font_id: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    kids: list[str] = []
    for number, lines in enumerate(pages):
        page_id, content_id = 4 + 2 * number, 5 + 2 * number
        kids.append(f"{page_id} 0 R")
        stream = "".join(
            f"BT /F1 12 Tf 72 {720 - 20 * index} Td ({line}) Tj ET\n"
            for index, line in enumerate(lines)
        )
        objects[page_id] = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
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


def make_row(row_ref: str, description: str) -> RawRow:
    return RawRow(
        row_ref=row_ref,
        columns={},
        txn_date=date(2027, 1, 2),
        posting_date=None,
        amount=Decimal("-1.00"),
        description=description,
        issuer_txn_id=None,
        pending=False,
        transaction_type="other",
        original_amount=None,
        original_currency=None,
    )


SUMMARY = StatementSummary(
    account_last4="0000",
    period_start=date(2027, 1, 1),
    period_end=date(2027, 1, 31),
    fields={"closing_balance": 100},
    extra={},
)


def test_csv_table_missing_column_raises_value_error():
    with pytest.raises(ValueError, match="Amount"):
        CsvTable.read(b"Date,Description\n", ["Date", "Amount"])


def test_csv_table_empty_file_raises_value_error():
    with pytest.raises(ValueError, match="Date"):
        CsvTable.read(b"", ["Date"])


def test_csv_table_reads_bom_and_strips_values():
    data = b"\xef\xbb\xbfDate , Description\r\n 01/02/2026 ,  Coffee  \r\n\r\nx\r\n"

    table = CsvTable.read(data, ["Date"])

    assert list(table) == [
        (2, {"Date": "01/02/2026", "Description": "Coffee"}),
        (4, {"Date": "x", "Description": ""}),
    ]


def test_csv_parser_skips_lines_its_hook_rejects():
    class FakeCsvParser(CsvParser):
        key = ParserKey("acme", "card", "csv")
        version = "1"
        required_columns = ("Description",)

        def to_row(self, row_number: int, columns: dict[str, str]) -> RawRow | None:
            if columns["Description"] == "Total":
                return None
            return make_row(str(row_number), columns["Description"])

    parser = FakeCsvParser()

    result = parser.parse(b"Description\nCoffee\nTotal\nTea\n")

    assert [row.description for row in result.rows] == ["Coffee", "Tea"]
    assert [row.row_ref for row in result.rows] == ["2", "4"]
    assert result.summary is None
    assert parser.name == "acme-card-csv"


def test_pdf_text_between_returns_section_lines():
    data = make_pdf(["Heading", "ACTIVITY", "01/02 Coffee 1.00"], ["TOTALS", "After"])

    text = PdfText.from_bytes(data)

    assert text.between("^ACTIVITY", "^TOTALS") == ["01/02 Coffee 1.00"]
    assert text.lines() == [
        "Heading",
        "ACTIVITY",
        "01/02 Coffee 1.00",
        "TOTALS",
        "After",
    ]
    assert len(text.pages) == 2


def test_pdf_text_between_handles_absent_markers():
    text = PdfText.from_lines([["a", "START", "b", "c"]])

    assert text.between("MISSING", "c") == []
    assert text.between("START", "MISSING") == ["b", "c"]


def test_pdf_text_search_returns_first_match_by_line():
    text = PdfText.from_lines([["Balance 1.00"], ["Balance 2.00"]])

    match = text.search(r"Balance (\S+)")

    assert match is not None
    assert match[1] == "1.00"
    assert text.search("absent") is None


class FakePdfParser(PdfStatementParser):
    key = ParserKey("acme", "card", "pdf")
    version = "1"

    def __init__(self, summary: StatementSummary | None) -> None:
        self.summary = summary
        self.seen: list[StatementSummary] = []

    def read_summary(self, text: PdfText) -> StatementSummary | None:
        return self.summary

    def read_rows(self, text: PdfText, summary: StatementSummary) -> list[RawRow]:
        self.seen.append(summary)
        return [make_row("1:1", text.lines()[0])]


def test_pdf_statement_parser_passes_summary_to_rows():
    parser = FakePdfParser(SUMMARY)

    result = parser.parse(make_pdf(["Coffee"]))

    assert parser.seen == [SUMMARY]
    assert result.summary is SUMMARY
    assert [row.description for row in result.rows] == ["Coffee"]
    assert parser.name == "acme-card-pdf"


def test_pdf_statement_parser_without_summary_returns_empty_result():
    parser = FakePdfParser(None)

    result = parser.parse(make_pdf(["Coffee"]))

    assert result.rows == []
    assert result.summary is None
    assert parser.seen == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,234.56", "1234.56"),
        ("-1,234.56", "-1234.56"),
        ("(1,234.56)", "-1234.56"),
        ("$1,234.56", "1234.56"),
        ("-$1,234.56", "-1234.56"),
        ("12", "12"),
    ],
)
def test_parse_amount_accepts_issuer_forms(text: str, expected: str):
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["12.3.4", "", "abc", "1,23.00", "(-1.00)", "NaN"])
def test_parse_amount_rejects_other_text(text: str):
    with pytest.raises(ValueError, match="amount"):
        parse_amount(text)


def test_infer_year_crosses_new_year():
    result = infer_year(12, 28, date(2027, 1, 1), date(2027, 1, 31))

    assert result == date(2026, 12, 28)


def test_infer_year_rejects_date_outside_period():
    with pytest.raises(ValueError, match="06/15"):
        infer_year(6, 15, date(2027, 1, 1), date(2027, 1, 31))


def test_infer_year_rejects_ambiguous_date():
    with pytest.raises(ValueError, match="01/15"):
        infer_year(1, 15, date(2026, 1, 1), date(2027, 1, 31))


def test_infer_year_handles_leap_day():
    result = infer_year(2, 29, date(2028, 2, 1), date(2028, 3, 1))

    assert result == date(2028, 2, 29)
