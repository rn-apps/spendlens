"""A household with a subscription whose price rose, for the savings tests."""

from dataclasses import dataclass
from datetime import date

from factories import (
    make_account,
    make_household,
    make_merchant,
    make_transaction,
)
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.db.models import Account, Household

# The charges of the subscription, one a month.
AMOUNTS = (1000, 1000, 1000, 1500, 1500)


@dataclass
class Subscribed:
    household: Household
    account: Account
    charge_ids: list[int]

    @property
    def filter(self) -> MetricFilter:
        return MetricFilter(
            household_id=self.household.id,
            date_from=date(2026, 1, 1),
            date_to=date(2026, 5, 31),
        )


async def make_subscribed(session: AsyncSession, **household: str) -> Subscribed:
    """A monthly subscription with a step-up, and one fee on the same card."""
    home = await make_household(session, **household)
    account = await make_account(session, home, last4="1234")
    merchant = await make_merchant(session, home.id, canonical_name="STREAMCO")
    ids = []
    for month, amount in enumerate(AMOUNTS, start=1):
        row = await make_transaction(
            session,
            account,
            txn_date=date(2026, month, 5),
            posting_date=date(2026, month, 6),
            amount_minor=-amount,
            merchant_id=merchant.id,
        )
        ids.append(row.id)
    await make_transaction(
        session,
        account,
        txn_date=date(2026, 3, 9),
        transaction_type="fee",
        amount_minor=-200,
    )
    return Subscribed(home, account, ids)
