"""What a report holds, ready to render: every figure is already a string."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "Drilldown",
    "DrilldownRow",
    "Report",
    "Section",
    "Table",
    "TableRow",
]


@dataclass(frozen=True)
class TableRow:
    """One row of a table.

    ``drilldown`` is the key of the list of transactions behind it, and ``bar``
    a width in percent.
    """

    cells: tuple[str, ...]
    drilldown: str | None = None
    bar: int | None = None


@dataclass(frozen=True)
class Table:
    """A table, with the sentence that stands in for it when it has no row."""

    headers: tuple[str, ...]
    rows: tuple[TableRow, ...]
    empty: str = "None."
    title: str | None = None


@dataclass(frozen=True)
class Section:
    """A titled part of a report: paragraphs and tables."""

    title: str
    blocks: tuple[str | Table, ...]


@dataclass(frozen=True)
class DrilldownRow:
    """One transaction and where it was read from.

    ``account`` is the account's last four digits.
    """

    posting_date: str
    transaction_date: str
    account: str
    merchant: str
    description: str
    amount: str
    amount_minor: int
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Drilldown:
    """The transactions behind one row. ``key`` is its anchor."""

    key: str
    title: str
    rows: tuple[DrilldownRow, ...]


@dataclass(frozen=True)
class Report:
    """A whole report."""

    title: str
    sections: tuple[Section, ...]
    drilldowns: tuple[Drilldown, ...]
