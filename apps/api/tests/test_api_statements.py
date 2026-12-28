"""Statements with their exceptions, and the months that have none."""

from datetime import date

import pytest
import pytest_asyncio
from factories import make_account, make_household, make_statement

from spendlens_api.db.models import ReconciliationException
from spendlens_api.ledger.queries import statement_coverage, statements

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Seeded:
    pass


@pytest_asyncio.fixture
async def seeded(session):
    seeded = Seeded()
    seeded.household = await make_household(session)
    seeded.card = await make_account(
        session, seeded.household, display_name="Card", closed_on=date(2026, 5, 3)
    )
    seeded.unused = await make_account(session, seeded.household, display_name="Unused")
    seeded.first = await make_statement(
        session,
        seeded.card,
        period_start=date(2025, 12, 5),
        period_end=date(2026, 1, 4),
        summary={"opening_balance": 0, "closing_balance": 0},
    )
    seeded.second = await make_statement(
        session,
        seeded.card,
        period_start=date(2026, 2, 5),
        period_end=date(2026, 3, 4),
        summary={"opening_balance": 0, "purchases": 500, "closing_balance": 500},
    )
    seeded.exception = ReconciliationException(
        household_id=seeded.household.id,
        statement_id=seeded.second.id,
        term="purchases",
        expected_minor=500,
        actual_minor=0,
        currency="USD",
        status="open",
    )
    session.add(seeded.exception)
    await session.commit()
    return seeded


async def test_statements_carry_account_period_state_balances_and_exceptions(
    api, seeded
):
    response = await api.get("/v1/statements")

    assert response.status_code == 200, response.text
    assert response.json()["currency"] == "USD"
    first, second = response.json()["items"]
    assert (first["id"], first["state"], first["exceptions"]) == (
        seeded.first.id,
        "reconciled",
        [],
    )
    assert (second["accountId"], second["accountName"]) == (seeded.card.id, "Card")
    assert (second["periodStart"], second["periodEnd"]) == (
        "2026-02-05",
        "2026-03-04",
    )
    assert (second["openingBalanceMinor"], second["closingBalanceMinor"]) == (0, 500)
    (exception,) = second["exceptions"]
    assert (exception["id"], exception["term"], exception["status"]) == (
        seeded.exception.id,
        "purchases",
        "open",
    )


async def test_coverage_runs_from_the_first_statement_to_the_close(api, seeded):
    response = await api.get("/v1/statements/coverage")

    assert response.status_code == 200, response.text
    card, unused = response.json()["items"]
    assert (card["accountId"], card["accountName"]) == (seeded.card.id, "Card")
    assert [(m["month"], m["covered"]) for m in card["months"]] == [
        ("2026-01", True),
        ("2026-02", False),
        ("2026-03", True),
        ("2026-04", False),
        ("2026-05", False),
    ]
    assert unused["months"] == []


async def test_another_households_statements_are_not_listed(session, seeded):
    other = await make_household(session)

    assert await statements(session, other.id) == []
    assert await statement_coverage(session, other.id) == []
