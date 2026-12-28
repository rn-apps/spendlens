"""The household report."""

import ast
import asyncio
from datetime import date
from pathlib import Path

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_household,
    make_import_job,
    make_merchant,
    make_raw_transaction,
    make_source_file,
    make_statement,
    make_transaction,
)
from golden import load_golden
from report_checks import drilldown, money, parse_html, rows, tables
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api import reports
from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.metrics import breakdown, summary
from spendlens_api.cli import main
from spendlens_api.db.models import ReconciliationException
from spendlens_api.money import format_minor
from spendlens_api.reports.household import build_household_report
from spendlens_api.reports.render import to_html, to_markdown

postgres = [pytest.mark.postgres, pytest.mark.asyncio]
GENERATED = date(2026, 3, 1)


def _pg(test):
    for mark in postgres:
        test = mark(test)
    return test


def _period(household_id: int) -> MetricFilter:
    return MetricFilter(
        household_id=household_id,
        date_from=date(2026, 1, 1),
        date_to=date(2026, 2, 28),
    )


@pytest_asyncio.fixture
async def golden(session: AsyncSession) -> MetricFilter:
    (household,) = await load_golden(session, only=1)
    return _period(household.id)


@pytest_asyncio.fixture
async def sourced(session: AsyncSession) -> MetricFilter:
    """One purchase with a provenance row and hostile text."""
    household = await make_household(session)
    account = await make_account(session, household, last4="4321")
    merchant = await make_merchant(session, household.id, canonical_name="A|B <i>")
    source = await make_source_file(
        session,
        household.id,
        original_filename="january.csv",
        blob_path="secret/blob/path",
        sha256="ab" * 32,
    )
    job = await make_import_job(session, account, source_file_id=source.id)
    row = await make_transaction(
        session,
        account,
        description="<script>x</script> 123456789012",
        merchant_id=merchant.id,
    )
    await make_raw_transaction(session, job, transaction_id=row.id, row_ref="row 17")
    return _period(household.id)


@_pg
async def test_household_report_summary_matches_analytics_totals(session, golden):
    report = await build_household_report(session, golden, GENERATED)

    assert {row.cells[0]: row.cells[1] for row in rows(report, "Summary")} == {
        "Gross spend": "296.00",
        "Net spend": "281.00",
        "Refunds": "15.00",
        "Financing cost": "11.00",
        "Income": "3,000.00",
        "Non-spend activity": "250.00",
    }


@_pg
async def test_household_report_category_mix_matches_breakdown(session, golden):
    report = await build_household_report(session, golden, GENERATED)

    net = await breakdown(session, golden, "category", "net")
    gross = {r.key: r for r in await breakdown(session, golden, "category", "gross")}
    assert [row.cells[:3] for row in rows(report, "Category mix")] == [
        (
            r.label,
            format_minor(gross[r.key].amount_minor, "USD"),
            format_minor(r.amount_minor, "USD"),
        )
        for r in net
    ]


@_pg
async def test_household_report_lists_data_quality_counts(session, golden):
    household = await make_household(session, name="unused")
    account = await make_account(session, household)
    statement = await make_statement(
        session, account, summary={"purchases": 1001, "closing_balance": 1001}
    )
    await make_transaction(session, account, posting_date=date(2026, 1, 15))
    await make_transaction(
        session,
        account,
        posting_date=date(2025, 1, 1),
        txn_date=None,
        status="unassigned",
    )
    session.add(
        ReconciliationException(
            household_id=household.id,
            statement_id=statement.id,
            term="purchases",
            expected_minor=1001,
            actual_minor=1000,
            currency="USD",
            status="open",
        )
    )
    await session.flush()

    report = await build_household_report(session, _period(household.id), GENERATED)

    assert dict(row.cells for row in rows(report, "Data quality")) == {
        "Statements reconciled": "0",
        "Statements resolved": "0",
        "Statements with an exception": "1",
        "Statements awaiting rows": "0",
        "Open exceptions": "1",
        "Unassigned rows": "1",
    }


@_pg
async def test_every_figure_row_links_to_a_drilldown_section_that_exists(
    session, golden
):
    report = await build_household_report(session, golden, GENERATED)
    page = parse_html(to_html(report))

    figure_rows = [
        row
        for section in report.sections[1:-1]
        for table in tables(report, section.title)
        for row in table.rows
    ]
    assert figure_rows
    assert all(row.drilldown in page.ids for row in figure_rows)
    assert len(page.links) == len(figure_rows)
    assert set(page.links) <= page.ids
    assert page.external == []


@_pg
async def test_drilldown_rows_show_file_name_import_job_and_row_reference(
    session, sourced
):
    report = await build_household_report(session, sourced, GENERATED)

    (row,) = drilldown(report, "summary-gross").rows
    assert row.account == "4321"
    (source,) = row.sources
    assert source.startswith("january.csv, import job ")
    assert source.endswith(", row 17")
    assert source in " ".join(parse_html(to_html(report)).text)


@_pg
async def test_drilldown_never_prints_blob_path_or_content_hash(session, sourced):
    report = await build_household_report(session, sourced, GENERATED)

    for text in (to_html(report), to_markdown(report)):
        assert "secret/blob/path" not in text
        assert "ab" * 32 not in text
        assert "123456789012" not in text


@_pg
async def test_drilldown_transaction_sum_equals_the_figure_it_backs(session, golden):
    report = await build_household_report(session, golden, GENERATED)

    def total(row) -> int:
        return sum(t.amount_minor for t in drilldown(report, row.drilldown).rows)

    totals = await summary(session, golden)
    figures = {row.cells[0]: total(row) for row in rows(report, "Summary")}
    assert figures == {
        "Gross spend": -totals.gross_spend_minor,
        "Net spend": -totals.net_spend_minor,
        "Refunds": totals.refunds_minor,
        "Financing cost": -totals.financing_cost_minor,
        "Income": totals.income_minor,
        "Non-spend activity": -totals.non_spend_activity_minor,
    }
    for title, column in (("Category mix", 2), ("Top merchants", 2)):
        for row in rows(report, title):
            assert format_minor(-total(row), "USD") == row.cells[column]
    for row in rows(report, "Monthly timeline"):
        assert format_minor(-total(row), "USD") == row.cells[3]


@_pg
async def test_markdown_and_html_contain_the_same_figures(session, golden):
    report = await build_household_report(session, golden, GENERATED)

    figures = money(" ".join(parse_html(to_html(report)).text))
    assert figures == money(to_markdown(report))
    assert "281.00" in figures


@_pg
async def test_same_data_and_date_give_byte_identical_output(session, golden):
    first = await build_household_report(session, golden, GENERATED)
    second = await build_household_report(session, golden, GENERATED)

    assert to_html(first).encode() == to_html(second).encode()
    assert to_markdown(first).encode() == to_markdown(second).encode()
    assert "2026-03-01" in to_markdown(first)


@_pg
async def test_html_escapes_merchant_and_description_text(session, sourced):
    report = await build_household_report(session, sourced, GENERATED)

    html, markdown = to_html(report), to_markdown(report)
    assert "&lt;script&gt;x&lt;/script&gt;" in html
    assert "<script" not in html
    assert "<i>" not in html
    assert "<script" not in markdown
    assert "A\\|B" in markdown


@_pg
async def test_empty_period_renders_zeros_and_a_no_transactions_note(session):
    household = await make_household(session)

    report = await build_household_report(session, _period(household.id), GENERATED)

    assert {row.cells[1] for row in rows(report, "Summary")} == {"0.00"}
    assert "No transactions in this period." in to_html(report)
    assert "No transactions in this period." in to_markdown(report)


def _runtime_imports(node: ast.AST):
    if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
        for child in node.orelse:
            yield from _runtime_imports(child)
        return
    if isinstance(node, ast.Import):
        yield from (alias.name for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        yield node.module or ""
    for child in ast.iter_child_nodes(node):
        yield from _runtime_imports(child)


def test_reports_package_does_not_import_sqlalchemy():
    modules = sorted(Path(reports.__file__).parent.rglob("*.py"))
    assert len(modules) > 1
    for module in modules:
        imported = _runtime_imports(ast.parse(module.read_text("utf-8")))
        assert not [n for n in imported if n.split(".")[0] == "sqlalchemy"], module


@pytest.mark.parametrize(
    ("args", "named"),
    [
        (["--to", "2026-02-28"], "--from"),
        (["--from", "2026-01-01"], "--to"),
        (["--from", "2026-13-01", "--to", "2026-02-28"], "--from"),
        (["--from", "2026-01-01", "--to", "soon"], "--to"),
        (["--from", "2026-03-01", "--to", "2026-02-28"], "--from"),
        (
            ["--from", "2026-01-01", "--to", "2026-02-28", "--date-basis", "x"],
            "--date-basis",
        ),
    ],
)
def test_report_command_rejects_missing_or_reversed_dates(
    args, named, capsys, monkeypatch
):
    monkeypatch.setenv("COLUMNS", "200")

    assert main(["report", *args]) != 0

    captured = capsys.readouterr()
    assert named in captured.out + captured.err


@_pg
async def test_report_command_writes_household_files_to_out_dir(
    cli_database: PostgresSchema, session: AsyncSession, golden, tmp_path: Path
):
    await session.commit()
    out = tmp_path / "out"

    args = ["report", "--from", "2026-01-01", "--to", "2026-02-28", "--out", str(out)]
    assert await asyncio.to_thread(main, args) == 0

    for suffix in ("html", "md"):
        written = out / f"household-2026-01-01_2026-02-28.{suffix}"
        assert "281.00" in written.read_text("utf-8")
