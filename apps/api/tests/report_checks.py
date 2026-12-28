"""Reading rendered reports in tests."""

import re
from html.parser import HTMLParser

from spendlens_api.reports.model import Drilldown, Report, Table, TableRow

_MONEY = re.compile(r"-?\d[\d,]*\.\d{2}(?!\d)")


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.links: list[str] = []
        self.text: list[str] = []
        self.external: list[str] = []
        self._style = False

    def handle_starttag(self, tag, attrs):
        self._style = tag == "style"
        for name, value in attrs:
            if name == "id":
                self.ids.add(value or "")
            if name == "href" and value and value.startswith("#"):
                self.links.append(value[1:])
            elif name in ("href", "src"):
                self.external.append(value or "")

    def handle_endtag(self, tag):
        self._style = False

    def handle_data(self, data):
        if not self._style:
            self.text.append(data)


def parse_html(text: str) -> _Parser:
    parser = _Parser()
    parser.feed(text)
    return parser


def money(text: str) -> list[str]:
    return sorted(_MONEY.findall(text))


def tables(report: Report, title: str) -> list[Table]:
    (section,) = [s for s in report.sections if s.title == title]
    return [block for block in section.blocks if isinstance(block, Table)]


def paragraphs(report: Report, title: str) -> list[str]:
    (section,) = [s for s in report.sections if s.title == title]
    return [block for block in section.blocks if isinstance(block, str)]


def rows(report: Report, title: str, index: int = 0) -> list[TableRow]:
    return list(tables(report, title)[index].rows)


def drilldown(report: Report, key: str | None) -> Drilldown:
    (found,) = [d for d in report.drilldowns if d.key == key]
    return found
