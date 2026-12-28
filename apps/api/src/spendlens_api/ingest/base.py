"""The canonical types every parser produces, and the parser registry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, Protocol, runtime_checkable

SourceFormat = Literal["csv", "ofx", "pdf"]

_MEDIA_TYPES: dict[str, SourceFormat] = {
    "text/csv": "csv",
    "application/vnd.ms-excel": "csv",
    "application/pdf": "pdf",
    "application/x-ofx": "ofx",
    "application/vnd.intu.qfx": "ofx",
}


@dataclass(frozen=True)
class RawRow:
    """One transaction line as a parser read it.

    `amount` is already signed from the account's point of view. At least one of
    `txn_date` and `posting_date` is set.
    """

    row_ref: str
    columns: dict[str, str]
    txn_date: date | None
    posting_date: date | None
    amount: Decimal
    description: str
    issuer_txn_id: str | None
    pending: bool
    transaction_type: str
    original_amount: Decimal | None
    original_currency: str | None
    merchant_text: str | None = None
    category_hint: str | None = None

    def __post_init__(self) -> None:
        for amount in (self.amount, self.original_amount):
            # Untyped callers can still pass a float.
            if amount is not None and not isinstance(amount, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance] - runtime guard
                raise TypeError("RawRow amounts must be Decimal")
        if self.txn_date is None and self.posting_date is None:
            raise ValueError(f"row {self.row_ref} has no date")


@dataclass(frozen=True)
class StatementSummary:
    """A statement's summary box, with money in integer minor units.

    `fields` uses issuer-neutral names, such as `opening_balance`,
    `closing_balance` and `balance_transfers`.
    """

    account_last4: str
    period_start: date
    period_end: date
    fields: dict[str, int]
    extra: dict[str, int | str]


@dataclass(frozen=True)
class ParseResult:
    """What a parser got from one file."""

    rows: list[RawRow]
    summary: StatementSummary | None


@dataclass(frozen=True)
class ParserKey:
    """What picks a parser: one per issuer, account type and format."""

    issuer: str
    account_type: str
    source_format: SourceFormat


@runtime_checkable
class Parser(Protocol):
    """Reads one issuer's file format for one account type."""

    @property
    def key(self) -> ParserKey: ...

    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    def parse(self, data: bytes) -> ParseResult:
        """Parse the bytes of one file."""
        ...


class AccountLike(Protocol):
    """The account facts that pick a parser."""

    @property
    def institution(self) -> str: ...

    @property
    def account_type(self) -> str: ...


_registry: dict[ParserKey, Parser] = {}


def register(parser: Parser) -> None:
    """Add `parser` to the registry. Raises `ValueError` if its key is taken."""
    if parser.key in _registry:
        raise ValueError(
            f"cannot register {parser.name}: "
            f"{_registry[parser.key].name} already has its key"
        )
    _registry[parser.key] = parser


def parser_names() -> list[str]:
    """The names of the registered parsers, sorted."""
    return sorted(parser.name for parser in _registry.values())


def get_parser(key: ParserKey) -> Parser:
    """The parser registered for `key`. Raises `KeyError` if there is none."""
    try:
        return _registry[key]
    except KeyError:
        known = ", ".join(parser_names()) or "none"
        raise KeyError(f"no parser for {key}; known parsers: {known}") from None


def parser_for(account: AccountLike, media_type: str) -> Parser:
    """The parser for a file of `media_type` belonging to `account`.

    Raises `ValueError` for an unsupported media type and `KeyError` when no
    parser is registered for the account.
    """
    source_format = _MEDIA_TYPES.get(media_type)
    if source_format is None:
        raise ValueError(f"unsupported media type {media_type!r}")
    return get_parser(
        ParserKey(account.institution, account.account_type, source_format)
    )
