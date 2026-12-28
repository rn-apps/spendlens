"""The savings report: ranked opportunities and reconciliation exceptions."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.rows import rows_by_id
from spendlens_api.analytics.savings import Opportunity, ranked_opportunities
from spendlens_api.db.models import Account, ReconciliationException, Statement
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.reconcile import open_exceptions, statement_states
from spendlens_api.money import format_minor
from spendlens_api.reports.drilldown import Drilldowns, home_currency
from spendlens_api.reports.household import period_section
from spendlens_api.reports.model import Report, Section, Table, TableRow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["build_savings_report"]


def _in_total(opportunity: Opportunity) -> str:
    if opportunity.status == "rejected":
        return "no, rejected"
    return "yes" if opportunity.counted else "no, overlaps a counted one"


def _total_line(total: int, currency: str) -> str:
    amount = format_minor(total, currency)
    return f"Estimated annual total of counted opportunities: {amount}"


async def _opportunities(
    session: AsyncSession, household_id: int, currency: str, lists: Drilldowns
) -> Section:
    ranked, total = await ranked_opportunities(session, household_id)
    # A stable sort: rejected ones go last, each group staying in rank order.
    ranked.sort(key=lambda o: o.status == "rejected")
    evidence = await rows_by_id(
        session,
        household_id,
        {i for o in ranked for i in o.evidence_transaction_ids},
    )
    by_id = {row.id: row for row in evidence}
    rows = tuple(
        TableRow(
            (
                str(number),
                each.title,
                each.type,
                format_minor(each.est_annual_effect_minor, currency),
                each.uncertainty,
                each.assumptions,
                each.status,
                _in_total(each),
            ),
            lists.add(
                f"opportunity-{each.id}",
                each.title,
                (by_id[i] for i in each.evidence_transaction_ids if i in by_id),
            ),
        )
        for number, each in enumerate(ranked, start=1)
    )
    headers = (
        "Rank",
        "Opportunity",
        "Type",
        "Annual effect",
        "Uncertainty",
        "Assumptions",
        "Status",
        "In total",
    )
    return Section(
        "Savings opportunities",
        (
            _total_line(total, currency),
            Table(headers, rows),
        ),
    )


async def _exceptions(session: AsyncSession, household_id: int) -> Section:
    repository = HouseholdRepository(session, household_id)
    last4 = {a.id: a.last4 for a in await repository.list(Account)}
    statements = {s.id: s for s in await repository.list(Statement)}

    def cells(row: ReconciliationException) -> tuple[str, ...]:
        statement = statements[row.statement_id]
        return (
            last4[statement.account_id],
            f"{statement.period_start} to {statement.period_end}",
            row.term,
            format_minor(row.expected_minor, row.currency),
            format_minor(row.actual_minor, row.currency),
            format_minor(row.actual_minor - row.expected_minor, row.currency),
        )

    headers = ("Account", "Period", "Term", "Expected", "Actual", "Difference")
    still_open = tuple(
        TableRow(cells(row)) for row in await open_exceptions(session, household_id)
    )
    resolved = tuple(
        TableRow((*cells(row), row.resolution_note or ""))
        for row in await repository.list(ReconciliationException)
        if row.status == "resolved"
    )
    unreconciled = [
        state
        for state in await statement_states(session, household_id)
        if state.state not in ("reconciled", "resolved")
    ]
    blocks: list[str | Table] = [
        Table(headers, still_open, title="Open"),
        Table((*headers, "Note"), resolved, title="Resolved"),
    ]
    if not unreconciled and not still_open:
        blocks.append("Every statement is reconciled.")
    else:
        # A statement can differ, or await rows, with no exception recorded.
        blocks.extend(
            f"Not reconciled: account {last4[s.account_id]}, {s.period_start} to "
            f"{s.period_end} ({s.state.replace('_', ' ')})"
            for s in unreconciled
        )
    return Section("Reconciliation exceptions", tuple(blocks))


async def build_savings_report(
    session: AsyncSession, filter: MetricFilter, generated_on: date
) -> Report:
    """Build the savings report from the stored opportunities.

    Run ``detect_savings`` first. Every opportunity and every open or resolved
    exception of the household is listed, whatever the period.
    """
    household_id = filter.household_id
    currency = await home_currency(session, household_id)
    lists = Drilldowns()
    sections = (
        period_section(filter, generated_on),
        await _opportunities(session, household_id, currency, lists),
        await _exceptions(session, household_id),
    )
    return Report(
        "Savings report",
        sections,
        await lists.build(session, household_id, currency),
    )
