"""The savings report and its reconciliation exceptions."""

import asyncio
from datetime import date
from pathlib import Path

import pytest
import pytest_asyncio
from factories import make_statement
from report_checks import drilldown, money, paragraphs, parse_html, rows
from rn_forge.sqlalchemy.testing import PostgresSchema
from savings_data import Subscribed, make_subscribed
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.savings import (
    detect_savings,
    ranked_opportunities,
    set_status,
)
from spendlens_api.cli import main
from spendlens_api.db.models import ReconciliationException
from spendlens_api.money import format_minor
from spendlens_api.reports.render import to_html, to_markdown
from spendlens_api.reports.savings import build_savings_report

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

GENERATED = date(2026, 6, 1)
OPPORTUNITIES = "Savings opportunities"
EXCEPTIONS = "Reconciliation exceptions"
ARGS = ["report", "--from", "2026-01-01", "--to", "2026-05-31", "--out"]


@pytest_asyncio.fixture
async def data(session: AsyncSession) -> Subscribed:
    found = await make_subscribed(session)
    await detect_savings(session, found.filter, {})
    return found


async def _report(session, data):
    return await build_savings_report(session, data.filter, GENERATED)


async def _exception(session, data, *, status="open", note=None, year=2024):
    statement = await make_statement(
        session,
        data.account,
        period_start=date(year, 1, 1),
        period_end=date(year, 1, 31),
        summary={"purchases": 5000},
    )
    session.add(
        ReconciliationException(
            household_id=data.household.id,
            statement_id=statement.id,
            term="purchases",
            expected_minor=5000,
            actual_minor=4990,
            currency="USD",
            status=status,
            resolution_note=note,
        )
    )
    await session.flush()


async def test_savings_report_lists_opportunities_ranked_by_effect(session, data):
    report = await _report(session, data)

    found, _ = await ranked_opportunities(session, data.household.id)
    listed = rows(report, OPPORTUNITIES)
    assert [row.cells[1] for row in listed] == [o.title for o in found]
    effects = [o.est_annual_effect_minor for o in found]
    assert effects == sorted(effects, reverse=True)


async def test_savings_report_shows_type_effect_uncertainty_assumptions_status(
    session, data
):
    report = await _report(session, data)

    (first, *_), _ = await ranked_opportunities(session, data.household.id)
    cells = rows(report, OPPORTUNITIES)[0].cells
    assert cells[2:7] == (
        first.type,
        format_minor(first.est_annual_effect_minor, "USD"),
        first.uncertainty,
        first.assumptions,
        first.status,
    )


async def test_savings_report_total_equals_sum_of_counted_effects(session, data):
    report = await _report(session, data)

    found, total = await ranked_opportunities(session, data.household.id)
    assert total == sum(o.est_annual_effect_minor for o in found if o.counted)
    assert any(
        format_minor(total, "USD") in text for text in paragraphs(report, OPPORTUNITIES)
    )


async def test_savings_report_marks_uncounted_overlaps_and_excludes_them_from_total(
    session, data
):
    report = await _report(session, data)

    marks = {row.cells[2]: row.cells[7] for row in rows(report, OPPORTUNITIES)}
    assert marks["unused_subscription"] == "yes"
    assert marks["price_increase"] == "no, overlaps a counted one"
    # 1,500 a month, and 200 of fees over 151 days.
    total = 1500 * 12 + 200 * 365 // 151
    assert any(
        format_minor(total, "USD") in text for text in paragraphs(report, OPPORTUNITIES)
    )


async def test_savings_report_evidence_links_to_source_rows(session, data):
    report = await _report(session, data)
    page = parse_html(to_html(report))

    found, _ = await ranked_opportunities(session, data.household.id)
    for row, each in zip(rows(report, OPPORTUNITIES), found, strict=True):
        assert row.drilldown in page.ids
        assert row.drilldown in page.links
        backing = drilldown(report, row.drilldown).rows
        assert len(backing) == len(each.evidence_transaction_ids)


async def test_savings_report_omits_rejected_from_total_but_lists_them_last(
    session, data
):
    found, _ = await ranked_opportunities(session, data.household.id)
    largest = found[0]
    await set_status(session, data.household.id, largest.id, "rejected", "keep")

    report = await _report(session, data)

    listed = rows(report, OPPORTUNITIES)
    assert listed[-1].cells[1] == largest.title
    assert listed[-1].cells[7] == "no, rejected"
    _, total = await ranked_opportunities(session, data.household.id)
    # The price rise now counts, as nothing larger holds its rows.
    assert largest.type == "unused_subscription"
    assert total == sum(o.est_annual_effect_minor for o in found[1:])


async def test_reconciliation_section_lists_every_open_exception(session, data):
    await _exception(session, data, year=2024)
    await _exception(session, data, year=2026)

    report = await _report(session, data)

    listed = [row.cells for row in rows(report, EXCEPTIONS)]
    assert listed == [
        ("1234", f"{y}-01-01 to {y}-01-31", "purchases", "50.00", "49.90", "-0.10")
        for y in (2024, 2026)
    ]


async def test_reconciliation_section_lists_resolved_exceptions_with_notes(
    session, data
):
    await _exception(session, data, status="resolved", note="bank error")

    report = await _report(session, data)

    (row,) = rows(report, EXCEPTIONS, 1)
    assert row.cells[0] == "1234"
    assert row.cells[-1] == "bank error"
    assert rows(report, EXCEPTIONS) == []


async def test_reconciliation_section_states_when_every_statement_is_reconciled(
    session, data
):
    report = await _report(session, data)
    assert "Every statement is reconciled." in paragraphs(report, EXCEPTIONS)

    await _exception(session, data)
    report = await _report(session, data)
    assert "Every statement is reconciled." not in paragraphs(report, EXCEPTIONS)


async def test_savings_report_has_html_and_markdown_with_same_figures(session, data):
    await _exception(session, data)

    report = await _report(session, data)

    figures = money(" ".join(parse_html(to_html(report)).text))
    assert figures == money(to_markdown(report))
    assert "-0.10" in figures


async def test_report_command_writes_all_four_files(
    cli_database: PostgresSchema, session: AsyncSession, tmp_path: Path
):
    await make_subscribed(session)
    await session.commit()

    assert await asyncio.to_thread(main, [*ARGS, str(tmp_path)]) == 0

    assert sorted(p.name for p in tmp_path.iterdir()) == [
        f"{name}-2026-01-01_2026-05-31.{suffix}"
        for name in ("household", "savings")
        for suffix in ("html", "md")
    ]


async def test_report_command_refreshes_savings_before_rendering(
    cli_database: PostgresSchema, session: AsyncSession, tmp_path: Path
):
    data = await make_subscribed(session)
    await session.commit()

    assert await asyncio.to_thread(main, [*ARGS, str(tmp_path)]) == 0

    found, _ = await ranked_opportunities(session, data.household.id)
    assert found
    written = (tmp_path / "savings-2026-01-01_2026-05-31.md").read_text("utf-8")
    assert "STREAMCO" in written
