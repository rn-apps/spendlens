"""Classification runs: the categories and audit events they write."""

from datetime import date
from typing import Any

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_transaction,
)
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession
from test_classify_rules import make_rule

from spendlens_api.db.models import (
    Account,
    AuditEvent,
    Category,
    ClassificationSuggestion,
    Household,
    Merchant,
    Transaction,
)
from spendlens_api.ledger.classify import ClassifyResult, classify_household
from spendlens_api.ledger.pipeline import process_household
from spendlens_api.ledger.taxonomy import load_taxonomy

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Books:
    """A household with the taxonomy and a merchant that has a default."""

    household: Household
    account: Account
    merchant: Merchant
    groceries: Category
    other: Category

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def setup(self) -> Books:
        self.household = await make_household(self.session)
        self.account = await make_account(self.session, self.household)
        self.groceries = await make_category(self.session, self.household.id)
        self.other = await make_category(self.session, self.household.id)
        self.merchant = await make_merchant(
            self.session,
            self.household.id,
            default_category_id=self.groceries.id,
        )
        return self

    async def row(self, **values: Any) -> Transaction:
        values = {"merchant_id": self.merchant.id} | values
        return await make_transaction(self.session, self.account, **values)

    async def run(self, **values: Any) -> ClassifyResult:
        return await classify_household(self.session, self.household.id, **values)

    async def rule(self) -> int:
        rule = await make_rule(
            self.session,
            self.household.id,
            conditions={"merchant_id": self.merchant.id},
            target_category_id=self.other.id,
        )
        return rule.id

    async def state(self, row: Transaction) -> tuple[int | None, str | None]:
        await self.session.refresh(row)
        return row.category_id, row.category_source

    async def events(self) -> list[AuditEvent]:
        query = select(AuditEvent).order_by(AuditEvent.id)
        return list(await self.session.scalars(query))

    async def slug(self, row: Transaction) -> str | None:
        await self.session.refresh(row)
        if row.category_id is None:
            return None
        category = await self.session.get(Category, row.category_id)
        assert category
        return category.slug


@pytest_asyncio.fixture
async def books(session: AsyncSession) -> Books:
    return await Books(session).setup()


async def test_classify_run_sets_category_and_source(books: Books):
    purchase = await books.row()
    payment = await books.row(transaction_type="card_payment")

    result = await books.run()

    assert await books.state(purchase) == (books.groceries.id, "merchant")
    assert await books.state(payment) == (None, None)
    assert (result.merchant, result.unclassified) == (1, 0)


async def test_classify_run_twice_changes_nothing_the_second_time(books: Books):
    await books.row()
    assert (await books.run()).changed == 1

    assert (await books.run()).changed == 0
    assert len(await books.events()) == 1


async def test_new_rule_reapplied_to_history_changes_matching_old_rows(
    books: Books,
):
    row = await books.row(txn_date=date(2020, 1, 1))
    await books.run()
    rule_id = await books.rule()

    await books.run()

    assert await books.state(row) == (books.other.id, "rule")
    last = (await books.events())[-1]
    assert (last.actor, last.entity_type, last.entity_id) == (
        "system:classify",
        "transaction",
        row.id,
    )
    assert last.before
    assert last.after
    assert last.before["category_id"] == books.groceries.id
    assert last.after["category_id"] == books.other.id
    assert last.after["rule_id"] == rule_id


async def test_reapply_leaves_manual_categories_untouched(books: Books):
    row = await books.row(category_id=books.groceries.id, category_source="manual")
    await books.rule()

    result = await books.run()

    assert await books.state(row) == (books.groceries.id, "manual")
    assert (result.manual, result.changed) == (1, 0)
    assert await books.events() == []


async def test_reapply_writes_one_audit_event_per_changed_row(books: Books):
    rows = [await books.row(), await books.row()]
    await books.row(merchant_id=None)
    await books.run()
    await books.rule()

    await books.run()

    events = await books.events()
    assert [event_.entity_id for event_ in events[2:]] == [row.id for row in rows]
    assert len(events) == 4


async def test_classify_dry_run_writes_nothing(books: Books):
    row = await books.row()

    result = await books.run(dry_run=True)

    assert (result.merchant, result.changed) == (1, 1)
    assert await books.state(row) == (None, None)
    assert await books.events() == []


async def test_classify_date_range_limits_rows(books: Books):
    days = (date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 4))
    rows = [await books.row(txn_date=None, posting_date=day) for day in days]

    await books.run(date_from=days[1], date_to=days[2])

    assert [(await books.state(row))[1] for row in rows] == [
        None,
        "merchant",
        "merchant",
        None,
    ]


async def test_classify_never_touches_other_household(books: Books):
    other = await Books(books.session).setup()
    row = await other.row()

    await books.run()

    assert await other.state(row) == (None, None)


async def test_classify_uses_accepted_suggestions_only(books: Books):
    rows = [await books.row(merchant_id=None) for _ in range(2)]
    for row, status in zip(rows, ("accepted", "pending"), strict=True):
        books.session.add(
            ClassificationSuggestion(
                household_id=books.household.id,
                transaction_id=row.id,
                source="llm",
                category_id=books.other.id,
                confidence=1,
                status=status,
            )
        )

    result = await books.run()

    assert await books.state(rows[0]) == (books.other.id, "suggestion")
    assert await books.state(rows[1]) == (None, None)
    assert (result.suggestion, result.unclassified) == (1, 1)


async def test_classify_falls_back_to_mcc_parent_then_category_hint(books: Books):
    await load_taxonomy(books.session, books.household.id)
    household_id = books.household.id
    with_mcc = await make_merchant(books.session, household_id, mcc="5541")
    child = await make_merchant(
        books.session, household_id, parent_merchant_id=books.merchant.id
    )
    plain = await make_merchant(books.session, household_id)
    hint = "food/coffee"
    by_mcc = await books.row(merchant_id=with_mcc.id, details={"category_hint": hint})
    by_parent = await books.row(merchant_id=child.id)
    # Two of each: the most recent wins the tie.
    hinted = [
        await books.row(
            merchant_id=plain.id,
            txn_date=date(2026, 2, day),
            details={"category_hint": slug},
        )
        for day, slug in (
            (1, "shopping/books"),
            (2, "shopping/books"),
            (3, hint),
            (4, hint),
        )
    ]
    unhinted = await books.row(merchant_id=plain.id, transaction_type="refund")
    alone = await books.row(merchant_id=None, details={"category_hint": hint})

    await books.run()

    assert await books.slug(by_mcc) == "transport/fuel"
    assert await books.state(by_parent) == (books.groceries.id, "merchant")
    assert [await books.slug(row) for row in [*hinted, unhinted, alone]] == [hint] * 6
    await books.session.refresh(plain)
    assert plain.default_category_id is None


async def test_classify_takes_brand_then_hint_then_word(books: Books):
    await load_taxonomy(books.session, books.household.id)
    household_id = books.household.id
    hint = {"category_hint": "shopping/books"}

    async def row(name: str, details: dict[str, str], **values: Any) -> Transaction:
        merchant = await make_merchant(
            books.session, household_id, canonical_name=name, **values
        )
        return await books.row(merchant_id=merchant.id, details=details)

    branded = await row("STARBUCKS", hint)
    hinted = await row("MADE UP PIZZA", hint)
    worded = await row("MADE UP GRILL", {})
    with_mcc = await row("DUNKIN", {}, mcc="5541")
    child = await row("COMED", {}, parent_merchant_id=books.merchant.id)
    owned = await row("NETFLIX", hint, default_category_id=books.other.id)
    fee = await books.row(
        merchant_id=branded.merchant_id,
        transaction_type="fee",
        description="MADE UP FEE",
    )

    await books.run()

    assert await books.slug(branded) == "food/coffee"
    assert await books.slug(hinted) == "shopping/books"
    assert await books.slug(worded) == "food/restaurants"
    assert await books.slug(with_mcc) == "transport/fuel"
    assert await books.state(child) == (books.groceries.id, "merchant")
    assert await books.state(owned) == (books.other.id, "merchant")
    assert await books.slug(fee) == "fees/bank-fees"
    assert (await books.state(branded))[1] == "merchant"
    merchant = await books.session.get(Merchant, branded.merchant_id)
    assert merchant
    assert merchant.default_category_id is None


async def test_classify_rule_beats_a_brand(books: Books):
    await load_taxonomy(books.session, books.household.id)
    books.merchant = await make_merchant(
        books.session, books.household.id, canonical_name="STARBUCKS"
    )
    row = await books.row()
    await books.rule()

    await books.run()

    assert await books.state(row) == (books.other.id, "rule")


async def test_process_household_assigns_merchants_then_classifies(books: Books):
    await load_taxonomy(books.session, books.household.id)
    row = await books.row(
        merchant_id=None,
        merchant="MADE UP STORE",
        details={"category_hint": "shopping/books"},
    )

    await process_household(books.session, books.household.id)

    assert await books.slug(row) == "shopping/books"
    assert row.merchant_id is not None


async def test_classify_queries_do_not_grow_with_rows(
    books: Books, migrated: PostgresSchema
):
    async def queries(rows: int, prefix: str) -> int:
        for number in range(rows):
            await books.row(
                merchant_id=None,
                merchant=f"{prefix} {number}",
                details={"category_hint": "shopping/books"},
            )
        seen: list[str] = []

        def note(*args: Any) -> None:
            seen.append(args[2])

        engine = migrated.engine.sync_engine
        event.listen(engine, "before_cursor_execute", note)
        try:
            await process_household(books.session, books.household.id)
        finally:
            event.remove(engine, "before_cursor_execute", note)
        return len(seen)

    await load_taxonomy(books.session, books.household.id)
    await books.rule()

    assert await queries(3, "ALPHA") == await queries(30, "BRAVO")
