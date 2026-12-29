"""Turning ledger rows into the lists a report links to."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from spendlens_api.analytics.rows import LedgerRow, Source, sources
from spendlens_api.db.models import Account, Household
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.queries import mask_digit_runs
from spendlens_api.money import format_minor
from spendlens_api.reports.model import Drilldown, DrilldownRow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["Drilldowns", "home_currency"]


async def home_currency(session: AsyncSession, household_id: int) -> str:
    """Return the currency the household's figures are shown in."""
    household = await session.get(Household, household_id)
    assert household is not None
    return household.home_currency


class Drilldowns:
    """Collects the transaction lists of a report as its rows are built."""

    def __init__(self) -> None:
        """Start with no list."""
        self._lists: list[tuple[str, str, Sequence[LedgerRow]]] = []

    def add(self, key: str, title: str, rows: Iterable[LedgerRow]) -> str:
        """Keep the list behind a row and return its key.

        Lines of one transaction become one row with the sum of their amounts.
        """
        self._lists.append((key, title, _merged(rows)))
        return key

    async def build(
        self, session: AsyncSession, household_id: int, currency: str
    ) -> tuple[Drilldown, ...]:
        """Return the lists, each row with its account and sources."""
        accounts = await HouseholdRepository(session, household_id).list(Account)
        last4 = {account.id: account.last4 for account in accounts}
        ids = {row.id for _, _, rows in self._lists for row in rows}
        found = await sources(session, household_id, ids)
        # One transaction can show different sums in different lists.
        shown = {
            (row.id, row.amount_minor): _shown(row, last4, found, currency)
            for _, _, rows in self._lists
            for row in rows
        }
        return tuple(
            Drilldown(
                key, title, tuple(shown[row.id, row.amount_minor] for row in rows)
            )
            for key, title, rows in self._lists
        )


def _merged(rows: Iterable[LedgerRow]) -> tuple[LedgerRow, ...]:
    """One row per transaction, in the order each first appears."""
    found: dict[int, LedgerRow] = {}
    for row in rows:
        held = found.get(row.id)
        found[row.id] = (
            row
            if held is None
            else replace(held, amount_minor=held.amount_minor + row.amount_minor)
        )
    return tuple(found.values())


def _shown(
    row: LedgerRow,
    last4: Mapping[int, str],
    found: Mapping[int, Sequence[Source]],
    currency: str,
) -> DrilldownRow:
    return DrilldownRow(
        posting_date=row.posting_date.isoformat() if row.posting_date else "",
        transaction_date=row.txn_date.isoformat() if row.txn_date else "",
        account=last4[row.account_id],
        merchant=row.merchant_name or "",
        description=mask_digit_runs(row.description),
        amount=format_minor(row.amount_minor, currency),
        amount_minor=row.amount_minor,
        sources=tuple(
            f"{source.file_name}, import job {source.import_job_id}, {source.row_ref}"
            for source in found.get(row.id, ())
        ),
    )
