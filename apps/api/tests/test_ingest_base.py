import dataclasses
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest

from spendlens_api.ingest import base
from spendlens_api.ingest.base import (
    Parser,
    ParseResult,
    ParserKey,
    RawRow,
    SourceFormat,
    get_parser,
    parser_for,
    parser_names,
    register,
)


@pytest.fixture(autouse=True)
def empty_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(base, "_registry", {})


class FakeParser:
    version = "1"

    def __init__(self, source_format: SourceFormat = "csv") -> None:
        self.key = ParserKey("acme", "card", source_format)
        self.name = f"acme-card-{source_format}"

    def parse(self, data: bytes) -> ParseResult:
        return ParseResult([], None)


@dataclass
class FakeAccount:
    institution: str = "acme"
    account_type: str = "card"


def make_row(**changes: object) -> RawRow:
    values: dict[str, object] = {
        "row_ref": "1",
        "columns": {},
        "txn_date": date(2026, 1, 2),
        "posting_date": None,
        "amount": Decimal("-1.00"),
        "description": "COFFEE",
        "issuer_txn_id": None,
        "pending": False,
        "transaction_type": "other",
        "original_amount": None,
        "original_currency": None,
    }
    return RawRow(**(values | changes))  # pyright: ignore[reportArgumentType]


def test_raw_row_rejects_float_amount():
    with pytest.raises(TypeError):
        make_row(amount=-1.0)
    with pytest.raises(TypeError):
        make_row(original_amount=-1.0)


def test_raw_row_requires_a_date():
    with pytest.raises(ValueError, match="date"):
        make_row(txn_date=None)
    assert make_row().posting_date is None


def test_raw_row_is_frozen():
    row = make_row()

    with pytest.raises(dataclasses.FrozenInstanceError):
        row.description = "x"  # pyright: ignore[reportAttributeAccessIssue]


def test_raw_row_hints_default_to_none():
    row = make_row()

    assert row.merchant_text is None
    assert row.category_hint is None


def test_register_parser_then_get_by_key():
    parser = FakeParser()

    register(parser)

    assert get_parser(parser.key) is parser
    assert parser.name in parser_names()


def test_register_duplicate_key_raises():
    register(FakeParser())

    with pytest.raises(ValueError, match="acme-card-csv"):
        register(FakeParser())


def test_get_parser_unknown_key_raises():
    register(FakeParser())

    with pytest.raises(KeyError, match="acme-card-csv"):
        get_parser(ParserKey("acme", "card", "pdf"))


def test_parser_for_picks_by_account_and_media_type():
    csv_parser, pdf_parser = FakeParser("csv"), FakeParser("pdf")
    register(csv_parser)
    register(pdf_parser)

    assert parser_for(FakeAccount(), "text/csv") is csv_parser
    assert parser_for(FakeAccount(), "application/vnd.ms-excel") is csv_parser
    assert parser_for(FakeAccount(), "application/pdf") is pdf_parser


@pytest.mark.parametrize(
    "media_type", ["application/x-ofx", "application/vnd.intu.qfx"]
)
def test_parser_for_maps_ofx_media_types(media_type: str):
    parser = FakeParser("ofx")
    register(parser)

    assert parser_for(FakeAccount(), media_type) is parser


def test_parser_for_unknown_media_type_raises():
    with pytest.raises(ValueError, match="image/png"):
        parser_for(FakeAccount(), "image/png")


def test_parser_for_without_parser_raises():
    with pytest.raises(KeyError, match="known"):
        parser_for(FakeAccount(), "text/csv")


def test_parser_protocol_is_runtime_checkable():
    class NoVersion:
        key = ParserKey("acme", "card", "csv")
        name = "acme-card-csv"

        def parse(self, data: bytes) -> ParseResult:
            return ParseResult([], None)

    assert isinstance(FakeParser(), Parser)
    assert not isinstance(NoVersion(), Parser)
