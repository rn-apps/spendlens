"""Setting up the household, its people and its accounts."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from rn_forge.commons.exceptions import AppException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import Account, Household, Person
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.db.session import current_household
from spendlens_api.ledger.taxonomy import load_taxonomy
from spendlens_api.money import to_minor

__all__ = [
    "AccountSummary",
    "HouseholdExists",
    "InvalidOption",
    "add_account",
    "init_household",
    "list_accounts",
]

_ACCOUNT_TYPES = ("credit_card", "checking", "savings", "brokerage")


class HouseholdExists(AppException):
    """The database already holds a household."""


class InvalidOption(AppException):
    """A value was refused. The message starts with the option that gave it."""


@dataclass(frozen=True)
class AccountSummary:
    """What a listing shows of one account."""

    id: int
    name: str
    account_type: str
    last4: str
    owner: str


def _minor(option: str, value: Decimal, currency: str) -> int:
    try:
        return to_minor(value, currency)
    except ValueError as exc:
        raise InvalidOption("{}: {}", option, exc) from exc


async def init_household(
    session: AsyncSession, *, name: str, members: Sequence[str], currency: str
) -> None:
    """Create the household and its members, then load the taxonomy.

    Raises:
        HouseholdExists: there is already a household.
        InvalidOption: a member is named twice or the currency is unknown.
    """
    if await session.scalar(select(Household.id).limit(1)) is not None:
        raise HouseholdExists("household exists")
    if len(set(members)) != len(members):
        raise InvalidOption("--member: each name must be different")
    _minor("--currency", Decimal(0), currency)
    household = Household(name=name, home_currency=currency)
    session.add(household)
    await session.flush()
    repository = HouseholdRepository(session, household.id)
    for member in members:
        repository.add(Person(household_id=household.id, display_name=member))
    await session.flush()
    await load_taxonomy(session, household.id)


async def add_account(
    session: AsyncSession,
    *,
    institution: str,
    account_type: str,
    last4: str,
    name: str,
    owner: str,
    currency: str | None = None,
    opened: date | None = None,
    closed: date | None = None,
    annual_fee: Decimal | None = None,
) -> None:
    """Add an account to the household, in its home currency unless given.

    Raises:
        HouseholdUnavailable: there is not exactly one household.
        InvalidOption: a value is malformed, the owner is unknown or the name
            is taken.
    """
    household = await current_household(session)
    repository = HouseholdRepository(session, household.id)
    if account_type not in _ACCOUNT_TYPES:
        raise InvalidOption("--type: must be one of {}", ", ".join(_ACCOUNT_TYPES))
    if not re.fullmatch(r"[0-9]{4}", last4):
        raise InvalidOption("--last4: must be exactly four digits")
    people = {p.display_name: p.id for p in await repository.list(Person)}
    if owner not in people:
        raise InvalidOption("--owner: no person is named {!r}", owner)
    if any(a.display_name == name for a in await repository.list(Account)):
        raise InvalidOption("--name: an account is already named {!r}", name)
    currency = currency or household.home_currency
    _minor("--currency", Decimal(0), currency)
    repository.add(
        Account(
            household_id=household.id,
            institution=institution,
            account_type=account_type,
            last4=last4,
            owner_person_id=people[owner],
            currency=currency,
            display_name=name,
            adapter_name=institution,
            annual_fee_minor=_minor("--annual-fee", annual_fee or Decimal(0), currency),
            opened_on=opened,
            closed_on=closed,
        )
    )
    await session.flush()


async def list_accounts(session: AsyncSession) -> Sequence[AccountSummary]:
    """Return the household's accounts, in id order.

    Raises:
        HouseholdUnavailable: there is not exactly one household.
    """
    household = await current_household(session)
    repository = HouseholdRepository(session, household.id)
    people = {p.id: p.display_name for p in await repository.list(Person)}
    return [
        AccountSummary(
            account.id,
            account.display_name,
            account.account_type,
            account.last4,
            people[account.owner_person_id],
        )
        for account in await repository.list(Account)
    ]
