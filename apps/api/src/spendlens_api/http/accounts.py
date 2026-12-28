"""Accounts and the people who own them."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter
from rn_forge.web.models import WireModel

from spendlens_api.http.dependencies import CurrentHousehold, Session
from spendlens_api.ledger import queries

__all__ = ["router"]

router = APIRouter(prefix="/v1")


class Account(WireModel):
    """One account. ``lastImportedOn`` is the UTC day of its last good import."""

    id: int
    name: str
    institution: str
    account_type: str
    last4: str
    currency: str
    owner_person_id: int
    owner: str
    statement_count: int
    last_imported_on: date | None


class AccountList(WireModel):
    """Every account."""

    items: list[Account]


class Person(WireModel):
    """A household member."""

    id: int
    name: str


class PersonList(WireModel):
    """Every household member."""

    items: list[Person]


@router.get("/accounts", operation_id="listAccounts", tags=["accounts"])
async def list_accounts(household: CurrentHousehold, session: Session) -> AccountList:
    """List the accounts."""
    rows = await queries.accounts(session, household.id)
    return AccountList(items=[Account.model_validate(row) for row in rows])


@router.get("/people", operation_id="listPeople", tags=["people"])
async def list_people(household: CurrentHousehold, session: Session) -> PersonList:
    """List the members."""
    rows = await queries.members(session, household.id)
    return PersonList(items=[Person.model_validate(row) for row in rows])
