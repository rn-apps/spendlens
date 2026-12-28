"""The household repository never crosses households."""

import pytest
from factories import make_account, make_household, make_merchant, make_transaction
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import Account, Merchant, Person, Transaction
from spendlens_api.db.repository import HouseholdRepository, OtherHousehold


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_household_scope_never_returns_other_household_rows(
    session: AsyncSession,
) -> None:
    first = await make_household(session)
    second = await make_household(session)
    rows: dict[int, list[Account | Transaction | Merchant]] = {}
    for household in (first, second):
        account = await make_account(session, household)
        txn = await make_transaction(session, account)
        merchant = await make_merchant(session, household.id)
        rows[household.id] = [account, txn, merchant]

    repository = HouseholdRepository(session, household_id=first.id)

    for mine, theirs in zip(rows[first.id], rows[second.id], strict=True):
        model = type(mine)
        assert [row.id for row in await repository.list(model)] == [mine.id]
        found = await repository.get(model, mine.id)
        assert found is not None and found.id == mine.id
        assert await repository.get(model, theirs.id) is None


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_add_refuses_a_row_of_another_household(session: AsyncSession) -> None:
    first = await make_household(session)
    second = await make_household(session)
    repository = HouseholdRepository(session, household_id=first.id)

    with pytest.raises(OtherHousehold):
        repository.add(Person(household_id=second.id, display_name="Theirs"))
    repository.add(Person(household_id=first.id, display_name="Mine"))
    await session.flush()

    assert [person.display_name for person in await repository.list(Person)] == ["Mine"]
