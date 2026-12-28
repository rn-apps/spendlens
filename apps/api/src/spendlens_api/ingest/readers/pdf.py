"""PDF statement extraction shared by parsers."""

from __future__ import annotations

import io
import re
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import pdfplumber

from spendlens_api.ingest.base import (
    ParseResult,
    ParserKey,
    RawRow,
    StatementSummary,
)

# A statement can list rows dated this long before its period opens.
_LEAD = timedelta(days=31)


def _extract_pages(data: bytes) -> list[list[str]]:
    """The text lines of each page. The only place that touches pdfplumber."""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [(page.extract_text() or "").splitlines() for page in pdf.pages]


@dataclass(frozen=True)
class PdfText:
    """A PDF's text, line by line. `pages` keeps the page breaks."""

    pages: tuple[tuple[str, ...], ...]

    @classmethod
    def from_bytes(cls, data: bytes) -> PdfText:
        """Extract the text layer of a PDF. No OCR is done."""
        return cls.from_lines(_extract_pages(data))

    @classmethod
    def from_lines(cls, pages: Sequence[Sequence[str]]) -> PdfText:
        """Build from lines already split by page."""
        return cls(tuple(tuple(page) for page in pages))

    def lines(self) -> list[str]:
        """Every line of every page, in order."""
        return [line for page in self.pages for line in page]

    def between(self, start_pattern: str, end_pattern: str) -> list[str]:
        """The lines after the first `start_pattern` and before `end_pattern`.

        Neither marker line is included. The result is empty if the start is
        absent, and runs to the last line if the end is.
        """
        section: list[str] = []
        inside = False
        for line in self.lines():
            if not inside:
                inside = re.search(start_pattern, line) is not None
            elif re.search(end_pattern, line):
                break
            else:
                section.append(line)
        return section

    def search(self, pattern: str) -> re.Match[str] | None:
        """The first line's match of `pattern`, or `None`."""
        matches = (re.search(pattern, line) for line in self.lines())
        return next((match for match in matches if match), None)


def infer_year(month: int, day: int, period_start: date, period_end: date) -> date:
    """Date a `MM/DD` line of a statement.

    The result lies from 31 days before `period_start` to `period_end`. Raises
    `ValueError` if no year, or more than one, puts it there.
    """
    earliest = period_start - _LEAD
    fits: list[date] = []
    for year in range(earliest.year, period_end.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:  # 29 February outside a leap year
            continue
        if earliest <= candidate <= period_end:
            fits.append(candidate)
    if len(fits) != 1:
        raise ValueError(
            f"cannot date {month:02}/{day:02} in a statement from "
            f"{period_start} to {period_end}"
        )
    return fits[0]


class PdfStatementParser(ABC):
    """Base for a statement parser.

    A subclass sets `key` and `version` and implements `read_summary` and
    `read_rows`.
    """

    key: ParserKey
    version: str

    @property
    def name(self) -> str:
        """`<issuer>-<account type>-<format>`."""
        return f"{self.key.issuer}-{self.key.account_type}-{self.key.source_format}"

    def parse(self, data: bytes) -> ParseResult:
        """Parse one statement. Without a summary box there are no rows."""
        text = PdfText.from_bytes(data)
        summary = self.read_summary(text)
        if summary is None:
            return ParseResult([], None)
        return ParseResult(self.read_rows(text, summary), summary)

    @abstractmethod
    def read_summary(self, text: PdfText) -> StatementSummary | None:
        """The summary box, or `None` if the statement has none."""

    @abstractmethod
    def read_rows(self, text: PdfText, summary: StatementSummary) -> list[RawRow]:
        """The activity rows. `summary` gives the period, for dating them."""
