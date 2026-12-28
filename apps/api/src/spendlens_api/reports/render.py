"""A report as one static HTML file, or as Markdown."""

from __future__ import annotations

from html import escape

from spendlens_api.reports.model import Drilldown, Report, Table

__all__ = ["to_html", "to_markdown"]

_STYLE = """\
body { font-family: sans-serif; margin: 2em; }
table { border-collapse: collapse; margin-bottom: 1em; }
th, td { border: 1px solid #ccc; padding: 0.2em 0.6em; text-align: left; }
.bar { display: inline-block; height: 0.7em; background: #4a78b5; }"""
_DRILLDOWN_HEADERS = (
    "Posting date",
    "Transaction date",
    "Account",
    "Merchant",
    "Description",
    "Amount",
    "Source",
)
_NO_ROWS = "No transactions."


def _cells(row: Drilldown) -> list[tuple[str, ...]]:
    return [
        (
            each.posting_date,
            each.transaction_date,
            each.account,
            each.merchant,
            each.description,
            each.amount,
            "; ".join(each.sources),
        )
        for each in row.rows
    ]


def _html_row(tag: str, cells: tuple[str, ...], *extra: str) -> str:
    inner = [f"<{tag}>{escape(cell)}</{tag}>" for cell in cells]
    inner += [f"<{tag}>{cell}</{tag}>" for cell in extra]
    return f"<tr>{''.join(inner)}</tr>"


def _html_table(table: Table) -> list[str]:
    lines = [f"<h3>{escape(table.title)}</h3>"] if table.title else []
    if not table.rows:
        return [*lines, f"<p>{escape(table.empty)}</p>"]
    linked = any(row.drilldown for row in table.rows)
    bars = any(row.bar is not None for row in table.rows)
    extra = (["Bar"] if bars else []) + (["Transactions"] if linked else [])
    lines += ["<table>", _html_row("th", table.headers, *extra)]
    for row in table.rows:
        added: list[str] = []
        if bars:
            width = row.bar or 0
            added.append(f'<span class="bar" style="width: {width}px"></span>')
        if linked:
            added.append(f'<a href="#{escape(row.drilldown or "")}">view</a>')
        lines.append(_html_row("td", row.cells, *added))
    return [*lines, "</table>"]


def to_html(report: Report) -> str:
    """Render *report* as a page that loads nothing from elsewhere."""
    lines = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{escape(report.title)}</title>",
        f"<style>\n{_STYLE}\n</style>",
        "</head>",
        "<body>",
        f"<h1>{escape(report.title)}</h1>",
    ]
    for section in report.sections:
        lines.append(f"<h2>{escape(section.title)}</h2>")
        for block in section.blocks:
            if isinstance(block, Table):
                lines += _html_table(block)
            else:
                lines.append(f"<p>{escape(block)}</p>")
    if report.drilldowns:
        lines.append("<h2>Transactions</h2>")
    for each in report.drilldowns:
        lines.append(f'<h3 id="{escape(each.key)}">{escape(each.title)}</h3>')
        if not each.rows:
            lines.append(f"<p>{_NO_ROWS}</p>")
            continue
        lines += ["<table>", _html_row("th", _DRILLDOWN_HEADERS)]
        lines += [_html_row("td", cells) for cells in _cells(each)]
        lines.append("</table>")
    lines += ["</body>", "</html>", ""]
    return "\n".join(lines)


# Backslash first, so that the ones added after it are not doubled.
_MARKDOWN = str.maketrans(
    {
        **{char: f"\\{char}" for char in "\\`*_[]|"},
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        "\n": " ",
        "\r": " ",
    }
)


def _text(value: str) -> str:
    return value.translate(_MARKDOWN)


def _markdown_row(cells: tuple[str, ...], *extra: str) -> str:
    return f"| {' | '.join([*map(_text, cells), *extra])} |"


def _markdown_grid(headers: tuple[str, ...], rows: list[str], *extra: str) -> list[str]:
    rule = f"|{' -- |' * (len(headers) + len(extra))}"
    return [_markdown_row(headers, *extra), rule, *rows, ""]


def _markdown_table(table: Table) -> list[str]:
    lines = [f"### {_text(table.title)}", ""] if table.title else []
    if not table.rows:
        return [*lines, _text(table.empty), ""]
    linked = any(row.drilldown for row in table.rows)
    rows = [
        _markdown_row(row.cells, *([f"[view](#{row.drilldown})"] if linked else []))
        for row in table.rows
    ]
    extra = ["Transactions"] if linked else []
    return [*lines, *_markdown_grid(table.headers, rows, *extra)]


def to_markdown(report: Report) -> str:
    """Render *report* as Markdown, with the transaction lists as an appendix."""
    lines = [f"# {_text(report.title)}", ""]
    for section in report.sections:
        lines += [f"## {_text(section.title)}", ""]
        for block in section.blocks:
            if isinstance(block, Table):
                lines += _markdown_table(block)
            else:
                lines += [_text(block), ""]
    if report.drilldowns:
        lines += ["## Transactions", ""]
    # The heading is the key, so that its generated anchor is the link's target.
    for each in report.drilldowns:
        lines += [f"### {each.key}", "", _text(each.title), ""]
        if not each.rows:
            lines += [_NO_ROWS, ""]
            continue
        rows = [_markdown_row(cells) for cells in _cells(each)]
        lines += _markdown_grid(_DRILLDOWN_HEADERS, rows)
    return "\n".join(lines)
