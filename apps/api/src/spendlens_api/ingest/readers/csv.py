"""CSV extraction shared by parsers."""

from __future__ import annotations

import csv
import io
import re
from abc import ABC, abstractmethod
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal

from spendlens_api.ingest.base import ParseResult, ParserKey, RawRow

_NUMBER = r"\$?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_AMOUNT = re.compile(rf"-?{_NUMBER}|\({_NUMBER}\)", re.ASCII)


def parse_amount(text: str) -> Decimal:
    """Parse an amount such as `-1,234.56`, `(1,234.56)` or `$1,234.56`.

    Parentheses mean negative. Raises `ValueError` for any other text.
    """
    if not _AMOUNT.fullmatch(text):
        raise ValueError(f"not an amount: {text!r}")
    value = Decimal(text.translate(str.maketrans("", "", "$,()")))
    return -value if text.startswith("(") else value


@dataclass(frozen=True)
class CsvTable:
    """A CSV file's lines as `(row_number, columns)`, with values stripped.

    `row_number` counts every record of the file, the header being 1.
    """

    rows: list[tuple[int, dict[str, str]]]

    @classmethod
    def read(cls, data: bytes, required: Sequence[str]) -> CsvTable:
        """Read UTF-8 CSV bytes, with or without a BOM.

        Blank lines are left out, short lines are padded with empty strings and
        values beyond the header are dropped. Raises `ValueError` naming any
        required column the header lacks.
        """
        records = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""))
        header = [name.strip() for name in next(records, list[str]())]
        missing = [name for name in required if name not in header]
        if missing:
            raise ValueError(f"missing required columns: {', '.join(missing)}")
        rows: list[tuple[int, dict[str, str]]] = []
        for row_number, record in enumerate(records, start=2):
            values = [value.strip() for value in record]
            if not any(values):
                continue
            values += [""] * (len(header) - len(values))
            rows.append((row_number, dict(zip(header, values, strict=False))))
        return cls(rows)

    def __iter__(self) -> Iterator[tuple[int, dict[str, str]]]:
        return iter(self.rows)


class CsvParser(ABC):
    """Base for a parser that turns each CSV line into at most one row.

    A subclass sets `key`, `version` and `required_columns` and implements
    `to_row`.
    """

    key: ParserKey
    version: str
    required_columns: Sequence[str]

    @property
    def name(self) -> str:
        """`<issuer>-<account type>-<format>`."""
        return f"{self.key.issuer}-{self.key.account_type}-{self.key.source_format}"

    def parse(self, data: bytes) -> ParseResult:
        """Parse the bytes of one CSV file. A CSV has no statement summary."""
        table = CsvTable.read(data, self.required_columns)
        rows = (self.to_row(number, columns) for number, columns in table)
        return ParseResult([row for row in rows if row is not None], None)

    @abstractmethod
    def to_row(self, row_number: int, columns: dict[str, str]) -> RawRow | None:
        """The row for one line, or `None` for a line that is not a transaction."""
