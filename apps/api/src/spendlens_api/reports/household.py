"""The household spending report."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from spendlens_api.analytics.anomalies import (
    cash_advances,
    fees_and_interest,
    spikes,
)
from spendlens_api.analytics.definitions import (
    INCOME_TYPES,
    NON_SPEND_TYPES,
    OUTFLOW_TYPES,
    REFUND_TYPES,
)
from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.metrics import breakdown, summary, trend
from spendlens_api.analytics.recurring import recurring_series
from spendlens_api.analytics.rows import LedgerRow, ledger_rows, rows_by_id
from spendlens_api.db.models import Account, Category
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.reconcile import (
    open_exceptions,
    statement_states,
    unassigned_count,
)
from spendlens_api.money import format_minor
from spendlens_api.reports.drilldown import Drilldowns, home_currency
from spendlens_api.reports.model import Report, Section, Table, TableRow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["build_household_report", "period_section"]

TOP_MERCHANTS = 20
_STATES = (
    ("reconciled", "Statements reconciled"),
    ("resolved", "Statements resolved"),
    ("exception", "Statements with an exception"),
    ("awaiting_rows", "Statements awaiting rows"),
)


def period_section(filter: MetricFilter, generated_on: date, *notes: str) -> Section:
    """Return the opening section: what the report covers and when it was made."""
    return Section(
        "Period",
        (
            f"Period: {filter.date_from} to {filter.date_to}",
            f"Date basis: {filter.date_basis}",
            f"Generated: {generated_on}",
            *notes,
        ),
    )


@dataclass(frozen=True)
class _Build:
    """What every section reads."""

    session: AsyncSession
    filter: MetricFilter
    currency: str
    rows: Sequence[LedgerRow]
    lists: Drilldowns

    def money(self, minor: int) -> str:
        return format_minor(minor, self.currency)

    def link(self, key: str, title: str, keep: Callable[[LedgerRow], bool]) -> str:
        return self.lists.add(key, title, filter(keep, self.rows))


def _of(rows: Iterable[int]) -> Callable[[LedgerRow], bool]:
    wanted = set(rows)
    return lambda row: row.id in wanted


_SPEND = OUTFLOW_TYPES + REFUND_TYPES


async def _summary(build: _Build) -> Section:
    totals = await summary(build.session, build.filter)
    accounts = await HouseholdRepository(build.session, build.filter.household_id).list(
        Account
    )
    cards = {a.id for a in accounts if a.account_type == "credit_card"}
    figures: tuple[tuple[str, str, int, Callable[[LedgerRow], bool]], ...] = (
        (
            "gross",
            "Gross spend",
            totals.gross_spend_minor,
            lambda r: r.transaction_type in OUTFLOW_TYPES,
        ),
        (
            "net",
            "Net spend",
            totals.net_spend_minor,
            lambda r: r.transaction_type in _SPEND,
        ),
        (
            "refunds",
            "Refunds",
            totals.refunds_minor,
            lambda r: r.transaction_type in REFUND_TYPES,
        ),
        (
            "financing",
            "Financing cost",
            totals.financing_cost_minor,
            lambda r: (
                r.transaction_type == "interest"
                or (r.transaction_type == "fee" and r.account_id in cards)
            ),
        ),
        (
            "income",
            "Income",
            totals.income_minor,
            lambda r: r.transaction_type in INCOME_TYPES,
        ),
        (
            "non-spend",
            "Non-spend activity",
            totals.non_spend_activity_minor,
            lambda r: r.transaction_type in NON_SPEND_TYPES and r.amount_minor < 0,
        ),
    )
    rows = tuple(
        TableRow(
            (label, build.money(amount)),
            build.link(f"summary-{key}", label, keep),
        )
        for key, label, amount, keep in figures
    )
    return Section("Summary", (Table(("Figure", "Amount"), rows),))


async def _timeline(build: _Build) -> Section:
    gross = {
        (r.month, r.key): r.amount_minor
        for r in await trend(build.session, build.filter, "person", "gross")
    }
    accounts = await HouseholdRepository(build.session, build.filter.household_id).list(
        Account
    )
    owners = {a.id: a.owner_person_id for a in accounts}
    rows: list[TableRow] = []
    for each in await trend(build.session, build.filter, "person", "net"):
        month = f"{each.month:%Y-%m}"

        def keep(row: LedgerRow, month: str = month, person: object = each.key) -> bool:
            return (
                row.transaction_type in _SPEND
                and f"{row.on:%Y-%m}" == month
                and owners[row.account_id] == person
            )

        rows.append(
            TableRow(
                (
                    month,
                    each.label,
                    build.money(gross.get((each.month, each.key), 0)),
                    build.money(each.amount_minor),
                ),
                build.link(
                    f"timeline-{month}-{each.key}", f"{each.label}, {month}", keep
                ),
            )
        )
    headers = ("Month", "Person", "Gross", "Net")
    return Section("Monthly timeline", (Table(headers, tuple(rows)),))


async def _category_mix(build: _Build) -> Section:
    total = (await summary(build.session, build.filter)).net_spend_minor
    gross = {
        r.key: r.amount_minor
        for r in await breakdown(build.session, build.filter, "category", "gross")
    }
    rows: list[TableRow] = []
    for each in await breakdown(build.session, build.filter, "category", "net"):
        # Refunds can leave no total to take a share of.
        share = Decimal(each.amount_minor * 100) / total if total > 0 else None

        def keep(row: LedgerRow, key: object = each.key) -> bool:
            return row.transaction_type in _SPEND and row.category_id == key

        rows.append(
            TableRow(
                (
                    each.label,
                    build.money(gross.get(each.key, 0)),
                    build.money(each.amount_minor),
                    "" if share is None else f"{share:.1f}%",
                ),
                build.link(f"category-{each.key or 'none'}", each.label, keep),
                None if share is None else max(0, min(100, int(share))),
            )
        )
    headers = ("Category", "Gross", "Net", "Share of net")
    return Section("Category mix", (Table(headers, tuple(rows)),))


async def _top_merchants(build: _Build) -> Section:
    gross = {
        r.key: r.amount_minor
        for r in await breakdown(build.session, build.filter, "merchant", "gross")
    }
    rows: list[TableRow] = []
    for each in await breakdown(
        build.session, build.filter, "merchant", "net", limit=TOP_MERCHANTS
    ):

        def keep(row: LedgerRow, key: object = each.key) -> bool:
            return row.transaction_type in _SPEND and row.merchant_id == key

        rows.append(
            TableRow(
                (
                    each.label,
                    build.money(gross.get(each.key, 0)),
                    build.money(each.amount_minor),
                ),
                build.link(f"merchant-{each.key or 'none'}", each.label, keep),
            )
        )
    headers = ("Merchant", "Gross", "Net")
    return Section("Top merchants", (Table(headers, tuple(rows)),))


async def _recurring(build: _Build) -> Section:
    # A series needs the charges before the period to be recognised.
    history = replace(build.filter, date_from=None)
    assert history.date_to is not None
    found = await recurring_series(build.session, history, as_of=history.date_to)
    charges = await rows_by_id(
        build.session,
        build.filter.household_id,
        [i for each in found for i in each.charge_ids],
    )
    rows: list[TableRow] = []
    for each in found:
        step = each.step_up
        key = build.lists.add(
            f"recurring-{each.merchant_id}",
            f"Charges of {each.merchant_name}",
            filter(_of(each.charge_ids), charges),
        )
        rows.append(
            TableRow(
                (
                    each.merchant_name,
                    each.cadence,
                    build.money(each.typical_amount_minor),
                    each.last_billed.isoformat(),
                    ""
                    if step is None
                    else f"{build.money(step.old_amount_minor)} to "
                    f"{build.money(step.new_amount_minor)}",
                ),
                key,
            )
        )
    headers = ("Merchant", "Cadence", "Typical amount", "Last billed", "Step-up")
    return Section("Recurring charges", (Table(headers, tuple(rows)),))


async def _spikes(build: _Build) -> Section:
    repository = HouseholdRepository(build.session, build.filter.household_id)
    names = {c.id: c.name for c in await repository.list(Category)}
    found = await spikes(build.session, build.filter)
    # A spike's month is judged whole, so its rows can precede the period.
    spent = await rows_by_id(
        build.session,
        build.filter.household_id,
        [i for each in found for i in each.transaction_ids],
    )
    rows: list[TableRow] = []
    for each in found:
        name = names[each.category_id] if each.category_id else "Uncategorized"
        month = f"{each.month:%Y-%m}"
        key = build.lists.add(
            f"spike-{each.category_id or 'none'}-{month}",
            f"{name}, {month}",
            filter(_of(each.transaction_ids), spent),
        )
        rows.append(
            TableRow(
                (
                    month,
                    name,
                    build.money(each.current_minor),
                    build.money(each.baseline_minor),
                ),
                key,
            )
        )
    headers = ("Month", "Category", "Net spend", "Baseline")
    return Section("Spikes", (Table(headers, tuple(rows)),))


async def _charges(build: _Build) -> Section:
    charged = await fees_and_interest(build.session, build.filter)
    advances = await cash_advances(build.session, build.filter)
    totals: list[TableRow] = []
    for kind, label, amount in (
        ("fee", "Fees", charged.fee_minor),
        ("interest", "Interest", charged.interest_minor),
        ("cash_advance", "Cash advances", advances.total_minor),
    ):

        def keep(row: LedgerRow, kind: str = kind) -> bool:
            return row.transaction_type == kind

        totals.append(
            TableRow(
                (label, build.money(amount)),
                build.link(f"charges-{kind}", label, keep),
            )
        )
    tables = [Table(("Charge", "Amount"), tuple(totals), title="Totals")]
    for name, column, found in (
        ("account", "Account", charged.by_account),
        ("month", "Month", charged.by_month),
    ):
        rows = tuple(
            TableRow(
                (each.transaction_type, each.label, build.money(each.amount_minor)),
                build.link(
                    f"{each.transaction_type}-{name}-{each.key}",
                    f"{each.transaction_type}, {each.label}",
                    _of(each.transaction_ids),
                ),
            )
            for each in found
        )
        headers = ("Charge", column, "Amount")
        tables.append(Table(headers, rows, title=f"Fees and interest by {name}"))
    items = tuple(
        TableRow(
            (
                each.advanced_on.isoformat(),
                each.account_name,
                each.merchant_name or "",
                build.money(each.amount_minor),
            ),
            build.link(
                f"cash-advance-{each.transaction_id}",
                f"Cash advance on {each.advanced_on}",
                _of((each.transaction_id,)),
            ),
        )
        for each in advances.items
    )
    headers = ("Date", "Account", "Merchant", "Amount")
    tables.append(Table(headers, items, title="Each cash advance"))
    return Section("Fees, interest and cash advances", tuple(tables))


async def _data_quality(build: _Build) -> Section:
    household_id = build.filter.household_id
    states = [s.state for s in await statement_states(build.session, household_id)]
    repository = HouseholdRepository(build.session, household_id)
    accounts = [a.id for a in await repository.list(Account)]
    counts = [(label, states.count(state)) for state, label in _STATES]
    counts.append(
        ("Open exceptions", len(await open_exceptions(build.session, household_id)))
    )
    counts.append(
        (
            "Unassigned rows",
            await unassigned_count(build.session, household_id, accounts),
        )
    )
    rows = tuple(TableRow((label, str(count))) for label, count in counts)
    return Section("Data quality", (Table(("Check", "Count"), rows),))


async def build_household_report(
    session: AsyncSession, filter: MetricFilter, generated_on: date
) -> Report:
    """Build the household report of a period with both dates set.

    Data quality covers every statement of the household, not the period's.
    """
    currency = await home_currency(session, filter.household_id)
    rows = await ledger_rows(session, filter)
    build = _Build(session, filter, currency, rows, Drilldowns())
    notes = () if rows else ("No transactions in this period.",)
    sections = [period_section(filter, generated_on, *notes)]
    for section in (
        _summary,
        _timeline,
        _category_mix,
        _top_merchants,
        _recurring,
        _spikes,
        _charges,
        _data_quality,
    ):
        sections.append(await section(build))
    lists = await build.lists.build(session, filter.household_id, currency)
    return Report("Household report", tuple(sections), lists)
