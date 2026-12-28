"""Giving transactions their merchant."""

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_household,
    make_merchant,
    make_transaction,
)
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    Household,
    Merchant,
    MerchantAlias,
    Transaction,
)
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.merchants import (
    UnknownMerchant,
    add_alias,
    assign_merchants,
)

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Books:
    household: Household
    account: Account

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def setup(self) -> Books:
        self.household = await make_household(self.session)
        self.account = await make_account(self.session, self.household)
        return self

    async def row(self, merchant: str) -> Transaction:
        return await make_transaction(self.session, self.account, merchant=merchant)

    async def alias(
        self, merchant: Merchant, pattern: str, pattern_type: str = "prefix"
    ) -> None:
        self.session.add(
            MerchantAlias(
                household_id=merchant.household_id,
                merchant_id=merchant.id,
                pattern=pattern,
                pattern_type=pattern_type,
            )
        )
        await self.session.flush()

    async def assign(self) -> None:
        await assign_merchants(self.session, self.household.id)

    async def merchants(self) -> list[Merchant]:
        repository = HouseholdRepository(self.session, self.household.id)
        return list(await repository.list(Merchant))

    async def aliases(self) -> list[MerchantAlias]:
        repository = HouseholdRepository(self.session, self.household.id)
        return list(await repository.list(MerchantAlias))

    async def merchant_of(self, row: Transaction) -> int | None:
        await self.session.refresh(row)
        return row.merchant_id


@pytest_asyncio.fixture
async def books(session: AsyncSession) -> Books:
    return await Books(session).setup()


async def test_assign_sets_merchant_on_matching_transactions(books: Books):
    merchant = await make_merchant(books.session, books.household.id)
    await books.alias(merchant, "MADE UP")
    row = await books.row("MADE UP STORE")

    await books.assign()

    assert await books.merchant_of(row) == merchant.id
    assert len(await books.merchants()) == 1


async def test_assign_creates_merchant_and_exact_alias_when_none_match(
    books: Books,
):
    first = await books.row("SQ *MADE UP DINER")
    second = await books.row("MADE UP DINER SPRINGFIELD CA")

    await books.assign()

    (merchant,) = await books.merchants()
    assert merchant.canonical_name == "MADE UP DINER"
    assert await books.merchant_of(first) == merchant.id
    assert await books.merchant_of(second) == merchant.id
    assert sorted((a.pattern, a.pattern_type) for a in await books.aliases()) == [
        ("MADE UP DINER SPRINGFIELD CA", "exact"),
        ("SQ *MADE UP DINER", "exact"),
    ]


async def test_assign_twice_creates_no_second_merchant(books: Books):
    await books.row("MADE UP STORE")
    await books.assign()
    later = await books.row("MADE UP STORE")

    await books.assign()

    (merchant,) = await books.merchants()
    assert len(await books.aliases()) == 1
    assert await books.merchant_of(later) == merchant.id


async def test_add_alias_reassigns_history_for_that_merchant_only(books: Books):
    target = await make_merchant(books.session, books.household.id)
    other = await make_merchant(books.session, books.household.id)
    await books.alias(other, "OTHER")
    await books.alias(other, "MADE UP", "contains")
    moved = await books.row("MADE UP STORE")
    kept = await books.row("OTHER PLACE")
    await books.assign()

    await add_alias(
        books.session, books.household.id, target.id, " made  up ", "prefix"
    )

    assert await books.merchant_of(moved) == target.id
    assert await books.merchant_of(kept) == other.id
    assert (await books.aliases())[-1].pattern == "MADE UP"


@pytest.mark.parametrize(("pattern", "kind"), [("  ", "exact"), ("A", "regex")])
async def test_add_alias_rejects_empty_pattern_and_unknown_kind(
    books: Books, pattern: str, kind: str
):
    merchant = await make_merchant(books.session, books.household.id)
    with pytest.raises(ValueError, match="alias"):
        await add_alias(books.session, books.household.id, merchant.id, pattern, kind)


async def test_add_alias_rejects_another_households_merchant(books: Books):
    other = await make_household(books.session)
    merchant = await make_merchant(books.session, other.id)
    with pytest.raises(UnknownMerchant):
        await add_alias(books.session, books.household.id, merchant.id, "MADE", "exact")


async def test_assign_never_reads_other_household_aliases(books: Books):
    other = await make_household(books.session)
    foreign = await make_merchant(books.session, other.id)
    await books.alias(foreign, "MADE UP")
    row = await books.row("MADE UP STORE")

    await books.assign()

    (merchant,) = await books.merchants()
    assert await books.merchant_of(row) == merchant.id != foreign.id


async def test_assign_gives_two_store_strings_of_one_brand_one_merchant(
    books: Books,
):
    first = await books.row("WM SUPERCENTER #12")
    second = await books.row("WAL-MART 0099 SPRINGFIELD CA")

    await books.assign()

    (merchant,) = await books.merchants()
    assert merchant.canonical_name == "WALMART"
    assert await books.merchant_of(first) == merchant.id
    assert await books.merchant_of(second) == merchant.id
    assert sorted((a.pattern, a.pattern_type) for a in await books.aliases()) == [
        ("WAL-MART 0099 SPRINGFIELD CA", "exact"),
        ("WM SUPERCENTER #12", "exact"),
    ]


async def test_assign_prefers_an_alias_to_a_brand(books: Books):
    merchant = await make_merchant(books.session, books.household.id)
    await books.alias(merchant, "STARBUCKS")
    row = await books.row("STARBUCKS STORE")

    await books.assign()

    assert await books.merchant_of(row) == merchant.id
    assert len(await books.merchants()) == 1


async def test_assign_never_names_a_merchant_after_a_word(books: Books):
    await books.row("MADE UP PIZZA")

    await books.assign()

    (merchant,) = await books.merchants()
    assert merchant.canonical_name == "MADE UP PIZZA"
