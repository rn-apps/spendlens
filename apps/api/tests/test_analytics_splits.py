"""The analytics figures on split transactions."""

from dataclasses import dataclass
from datetime import date

import pytest
import pytest_asyncio
from factories import (
    add_parts,
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_person,
    make_transaction,
)
from golden import load_golden, read_golden
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.anomalies import cash_advances, refund_summary
from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.analytics.metrics import breakdown, summary
from spendlens_api.db.models import (
    Account,
    Category,
    Household,
    Person,
    Transaction,
)

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

PERIOD = {
    "from": read_golden("ledger")["period"]["from"],
    "to": read_golden("ledger")["period"]["to"],
}
JANUARY = {"from": "2026-01-01", "to": "2026-01-31"}
FEBRUARY = {"from": "2026-02-01", "to": "2026-02-28"}
DIMENSIONS = ("category", "top_category", "person", "account", "merchant")


@dataclass
class Ledger:
    """One account owned by Alex, another member Sam and four categories.

    ``food`` is under ``living``. ``own`` is the category of the split
    transactions, which none of their parts has.
    """

    household: Household
    owner: Person
    sam: Person
    account: Account
    living: Category
    food: Category
    gifts: Category
    own: Category


@pytest_asyncio.fixture
async def ledger(session: AsyncSession) -> Ledger:
    household = await make_household(session)
    owner = await make_person(session, household, display_name="Alex")
    sam = await make_person(session, household, display_name="Sam")
    account = await make_account(session, household, owner)
    living = await make_category(session, household.id, name="Living")
    food = await make_category(session, household.id, name="Food", parent_id=living.id)
    gifts = await make_category(session, household.id, name="Gifts")
    own = await make_category(session, household.id, name="Own")
    return Ledger(household, owner, sam, account, living, food, gifts, own)


async def _row(
    session: AsyncSession, ledger: Ledger, amount: int, **overrides
) -> Transaction:
    values = {"amount_minor": amount, "category_id": ledger.own.id} | overrides
    return await make_transaction(session, ledger.account, **values)


async def _get(api, path: str, **params):
    response = await api.get(f"/v1/analytics/{path}", params=params)
    assert response.status_code == 200
    return response.json()


async def _amounts(api, dimension: str, measure: str, **params) -> dict[str, int]:
    body = await _get(api, "breakdown", dimension=dimension, measure=measure, **params)
    return {row["label"]: row["amountMinor"] for row in body["items"]}


async def test_parts_count_under_their_own_category_and_person(api, session, ledger):
    bought = await _row(session, ledger, -1000)
    await add_parts(session, bought, ledger.food, -600, person=ledger.sam)
    await add_parts(session, bought, ledger.gifts, -400)
    refunded = await _row(session, ledger, 200, transaction_type="refund")
    await add_parts(session, refunded, ledger.food, 150, person=ledger.owner)
    await add_parts(session, refunded, ledger.gifts, 50)
    await session.commit()

    assert await _amounts(api, "category", "gross") == {"Food": 600, "Gifts": 400}
    assert await _amounts(api, "category", "net") == {"Food": 450, "Gifts": 350}
    assert await _amounts(api, "top_category", "gross") == {
        "Living": 600,
        "Gifts": 400,
    }
    assert await _amounts(api, "top_category", "net") == {"Living": 450, "Gifts": 350}
    assert await _amounts(api, "person", "gross") == {"Sam": 600, "Alex": 400}
    assert await _amounts(api, "person", "net") == {"Sam": 600, "Alex": 200}


async def _split_parts_of(session: AsyncSession, household_id: int) -> None:
    """Split a purchase, a refund, an income and a fee into three parts each."""
    member = await make_person(
        session, await session.get_one(Household, household_id), display_name="Sam"
    )
    categories = list(
        await session.scalars(
            select(Category)
            .where(Category.household_id == household_id)
            .order_by(Category.id)
        )
    )
    for kind in ("purchase", "refund", "income", "fee"):
        row = (
            await session.scalars(
                select(Transaction)
                .where(
                    Transaction.household_id == household_id,
                    Transaction.transaction_type == kind,
                )
                .order_by(Transaction.id)
                .limit(1)
            )
        ).one()
        third = int(row.amount_minor / 3)
        await add_parts(session, row, categories[0], third, person=member)
        await add_parts(session, row, categories[1], third)
        await add_parts(session, row, categories[2], row.amount_minor - 2 * third)
    await session.commit()


async def _unfiltered(api) -> list[object]:
    answers = [
        await _get(api, "summary", **PERIOD),
        await _get(api, "pace", **PERIOD),
        await _get(api, "monthly", **PERIOD),
        await _get(api, "fees", **PERIOD),
    ]
    for dimension in ("month", "account", "merchant"):
        for measure in ("gross", "net"):
            answers.append(await _amounts(api, dimension, measure, **PERIOD))
    return answers


async def test_splitting_changes_no_unfiltered_total(api, session):
    (household,) = await load_golden(session, only=1)
    await session.commit()
    before = await _unfiltered(api)

    await _split_parts_of(session, household.id)

    assert await _unfiltered(api) == before


async def test_every_breakdown_still_adds_up_to_the_total(api, session):
    (household,) = await load_golden(session, only=1)
    await _split_parts_of(session, household.id)

    totals = (await _get(api, "summary", **PERIOD))["current"]
    for measure in ("gross", "net"):
        total = totals[f"{measure}SpendMinor"]
        for dimension in (*DIMENSIONS, "month"):
            rows = await _amounts(api, dimension, measure, **PERIOD)
            assert sum(rows.values()) == total, (dimension, measure)
        for dimension in DIMENSIONS:
            body = await _get(
                api, "trend", dimension=dimension, measure=measure, **PERIOD
            )
            moved = sum(row["amountMinor"] for row in body["items"])
            assert moved == total, (dimension, measure)


async def _figures(api, **params) -> tuple[int, int, int, int]:
    """Gross spend, the last pace point, January's net spend and the fees."""
    totals = await _get(api, "summary", **JANUARY, **params)
    pace = await _get(api, "pace", **JANUARY, **params)
    monthly = await _get(api, "monthly", **JANUARY, **params)
    fees = await _get(api, "fees", **JANUARY, **params)
    return (
        totals["current"]["grossSpendMinor"],
        pace["current"][-1]["amountMinor"],
        monthly["items"][-1]["netSpendMinor"],
        fees["feeMinor"],
    )


async def test_a_category_or_person_filter_counts_the_matching_parts(
    api, session, ledger
):
    bought = await _row(session, ledger, -1000)
    await add_parts(session, bought, ledger.food, -600, person=ledger.sam)
    await add_parts(session, bought, ledger.gifts, -400)
    await _row(session, ledger, -100, category_id=ledger.food.id)
    fee = await _row(session, ledger, -90, transaction_type="fee")
    await add_parts(session, fee, ledger.food, -60, person=ledger.sam)
    await add_parts(session, fee, ledger.gifts, -30)
    await session.commit()

    assert await _figures(api, categoryId=ledger.food.id) == (760, 760, 760, 60)
    assert await _figures(api, categoryId=ledger.living.id) == (760, 760, 760, 60)
    assert await _figures(api, personId=ledger.sam.id) == (660, 660, 660, 60)


async def test_a_category_and_a_person_must_match_the_same_part(api, session, ledger):
    bought = await _row(session, ledger, -1000)
    await add_parts(session, bought, ledger.food, -600, person=ledger.sam)
    await add_parts(session, bought, ledger.gifts, -400, person=ledger.owner)
    await session.commit()

    async def gross(person: Person) -> int:
        body = await _get(api, "summary", categoryId=ledger.food.id, personId=person.id)
        return body["current"]["grossSpendMinor"]

    assert await gross(ledger.owner) == 0
    assert await gross(ledger.sam) == 600


async def test_a_split_row_without_its_own_category_is_not_uncategorized(
    api, session, ledger
):
    bought = await _row(session, ledger, -1000, category_id=None)
    await add_parts(session, bought, ledger.food, -600)
    await add_parts(session, bought, ledger.gifts, -400)
    await _row(session, ledger, -100, category_id=None)
    await session.commit()

    assert await _amounts(api, "category", "gross") == {
        "Food": 600,
        "Gifts": 400,
        "Uncategorized": 100,
    }
    found = await summary(
        session, MetricFilter(ledger.household.id, uncategorized=True)
    )
    assert found.gross_spend_minor == 100


async def test_a_split_row_counts_once(api, session, ledger):
    bought = await _row(session, ledger, -1000, status="review")
    await add_parts(session, bought, ledger.food, -600)
    await add_parts(session, bought, ledger.gifts, -400)
    await session.commit()

    assert (await _get(api, "summary"))["current"]["reviewCount"] == 1


async def test_a_spike_lists_a_split_transaction_once(api, session, ledger):
    for month in range(1, 5):
        await _row(
            session,
            ledger,
            -1000,
            txn_date=date(2026, month, 10),
            category_id=ledger.food.id,
        )
    bought = await _row(session, ledger, -16000, txn_date=date(2026, 5, 10))
    await add_parts(session, bought, ledger.food, -10000, -5000)
    await add_parts(session, bought, ledger.gifts, -1000)
    await session.commit()

    (spike,) = (await _get(api, "spikes"))["items"]

    assert (spike["categoryId"], spike["month"]) == (ledger.food.id, "2026-05-01")
    assert spike["currentMinor"] == 15000
    assert spike["transactionIds"] == [bought.id]


async def test_changes_compare_the_parts(api, session, ledger):
    await _row(
        session,
        ledger,
        -500,
        txn_date=date(2026, 1, 10),
        category_id=ledger.food.id,
    )
    bought = await _row(session, ledger, -1000, txn_date=date(2026, 2, 10))
    await add_parts(session, bought, ledger.food, -700)
    await add_parts(session, bought, ledger.gifts, -300)
    await session.commit()

    body = await _get(
        api, "changes", dimension="category", measure="net", movers=1, **FEBRUARY
    )

    def shown(rows):
        return [
            (row["label"], row["amountMinor"], row["differenceMinor"]) for row in rows
        ]

    assert shown(body["items"]) == [("Food", 700, 200), ("Gifts", 300, 300)]
    assert shown(body["movers"]) == [("Gifts", 300, 300)]
    assert body["restDifferenceMinor"] == 200


async def test_a_split_subscription_keeps_its_amount_and_cadence(api, session, ledger):
    merchant = await make_merchant(
        session, ledger.household.id, canonical_name="STREAM"
    )
    charges: list[Transaction] = []
    for month in range(1, 7):
        charges.append(
            await _row(
                session,
                ledger,
                -1000,
                txn_date=date(2026, month, 5),
                merchant_id=merchant.id,
                category_id=ledger.own.id if month == 3 else ledger.food.id,
            )
        )
    await add_parts(session, charges[2], ledger.food, -700)
    await add_parts(session, charges[2], ledger.gifts, -300)
    await session.commit()

    for params in ({}, {"categoryId": ledger.food.id}):
        (series,) = (await _get(api, "recurring", **params))["items"]
        assert series["cadence"] == "monthly", params
        assert series["typicalAmountMinor"] == 1000, params
        assert series["transactionIds"] == [charge.id for charge in charges], params


async def test_refunds_and_cash_advances_add_up_the_matching_parts(session, ledger):
    refunded = await _row(session, ledger, 1000, transaction_type="refund")
    await add_parts(session, refunded, ledger.food, 600, 100)
    await add_parts(session, refunded, ledger.gifts, 300)
    plain = await _row(
        session, ledger, 50, transaction_type="refund", category_id=ledger.food.id
    )
    advance = await _row(session, ledger, -2000, transaction_type="cash_advance")
    await add_parts(session, advance, ledger.food, -1500, -300)
    await add_parts(session, advance, ledger.gifts, -200)
    await session.commit()
    criteria = MetricFilter(
        ledger.household.id, category_ids=frozenset({ledger.food.id})
    )

    (returned,) = await refund_summary(session, criteria)
    advances = await cash_advances(session, criteria)

    assert (returned.total_minor, returned.count) == (750, 2)
    assert returned.transaction_ids == (refunded.id, plain.id)
    assert [(item.transaction_id, item.amount_minor) for item in advances.items] == [
        (advance.id, 1800)
    ]
    assert advances.total_minor == 1800
    assert advances.transaction_ids == (advance.id,)


async def test_parts_of_another_household_are_not_read(session, ledger):
    other = await make_household(session)
    stranger = await make_person(session, other)
    theirs = await make_category(session, other.id)
    bought = await _row(session, ledger, -1000)
    (part,) = await add_parts(session, bought, theirs, -1000, person=stranger)
    part.household_id = other.id
    await session.commit()
    mine = MetricFilter(ledger.household.id)

    assert (await summary(session, mine)).gross_spend_minor == 1000
    for dimension, label in (("category", "Own"), ("person", "Alex")):
        rows = await breakdown(session, mine, dimension, "gross")
        assert [(row.label, row.amount_minor) for row in rows] == [(label, 1000)]
    by_own = MetricFilter(ledger.household.id, category_ids=frozenset({ledger.own.id}))
    assert (await summary(session, by_own)).gross_spend_minor == 1000
    by_stranger = MetricFilter(ledger.household.id, person_ids=frozenset({stranger.id}))
    assert (await summary(session, by_stranger)).gross_spend_minor == 0
