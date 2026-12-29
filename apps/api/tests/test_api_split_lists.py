"""The transaction list and its export on split transactions."""

import csv
import io
from dataclasses import dataclass
from datetime import date

import pytest
import pytest_asyncio
from factories import (
    add_parts,
    make_account,
    make_category,
    make_household,
    make_person,
    make_transaction,
)
from golden import load_golden, read_golden
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.definitions import OUTFLOW_TYPES, REFUND_TYPES
from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.db.models import (
    Account,
    Category,
    Household,
    Person,
    Transaction,
)
from spendlens_api.ledger import queries

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

PERIOD = dict(read_golden("ledger")["period"])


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


async def _three_parts(session: AsyncSession, ledger: Ledger) -> Transaction:
    """-1000: -600 of food for Sam, -100 of food and -300 of gifts for Alex."""
    bought = await _row(session, ledger, -1000, description="BIG SHOP")
    (first,) = await add_parts(session, bought, ledger.food, -600, person=ledger.sam)
    first.memo = "=weekly 100% milk"
    await add_parts(session, bought, ledger.food, -100)
    (last,) = await add_parts(session, bought, ledger.gifts, -300)
    last.memo = "birthday"
    await session.flush()
    return bought


async def _list(api, **params):
    response = await api.get("/v1/transactions", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _export(api, **params) -> tuple[list[str], list[dict[str, str]]]:
    response = await api.get("/v1/transactions/export.csv", params=params)
    assert response.status_code == 200, response.text
    reader = csv.DictReader(io.StringIO(response.text))
    rows = list(reader)
    return list(reader.fieldnames or ()), rows


def _minor(amount: str) -> int:
    return int(amount.replace(".", ""))


async def test_a_category_or_person_filter_lists_a_split_once(api, session, ledger):
    bought = await _three_parts(session, ledger)
    await session.commit()

    for params, matching in (
        ({"categoryId": ledger.food.id}, -700),
        ({"categoryId": ledger.living.id}, -700),
        ({"personId": ledger.owner.id}, -400),
    ):
        body = await _list(api, **params)

        assert (body["totalCount"], body["sumMinor"]) == (1, matching), params
        (row,) = body["items"]
        assert row["id"] == bought.id
        assert (row["matchingMinor"], row["amountMinor"]) == (matching, -1000)
        assert row["isSplit"] is True
        assert row["categoryId"] == ledger.own.id


async def test_an_unfiltered_list_shows_whole_amounts(api, session, ledger):
    await _three_parts(session, ledger)
    await _row(session, ledger, -50, txn_date=date(2026, 1, 1))
    await session.commit()

    body = await _list(api)

    assert (body["totalCount"], body["sumMinor"]) == (2, -1050)
    assert [
        (row["isSplit"], row["amountMinor"], row["matchingMinor"])
        for row in body["items"]
    ] == [(True, -1000, -1000), (False, -50, -50)]


async def _split_golden(session: AsyncSession, household_id: int) -> None:
    """Split a purchase, a refund and a fee over categories and people."""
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
    own = await make_category(session, household_id, name="Own")
    for kind in ("purchase", "refund", "fee"):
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
        row.category_id = own.id
        third = int(row.amount_minor / 3)
        await add_parts(session, row, categories[0], third, person=member)
        await add_parts(session, row, categories[1], third)
        await add_parts(session, row, categories[2], row.amount_minor - 2 * third)
    await session.commit()


async def test_the_list_adds_up_to_the_figure(api, session):
    (household,) = await load_golden(session, only=1)
    await _split_golden(session, household.id)
    measures = {"gross": OUTFLOW_TYPES, "net": OUTFLOW_TYPES + REFUND_TYPES}

    for dimension, param in (("category", "categoryId"), ("person", "personId")):
        for measure, types in measures.items():
            body = (
                await api.get(
                    "/v1/analytics/breakdown",
                    params=PERIOD | {"dimension": dimension, "measure": measure},
                )
            ).json()
            assert body["items"]
            for figure in body["items"]:
                key = figure["key"]
                narrowed = {"uncategorized": "true"} if key is None else {param: key}
                listed = await _list(
                    api,
                    **PERIOD,
                    **narrowed,
                    type=list(types),
                    status=["unassigned", "posted"],
                )
                assert listed["sumMinor"] == -figure["amountMinor"], (
                    dimension,
                    measure,
                    figure["label"],
                )


async def test_sorting_by_amount_uses_the_matching_amount(api, session, ledger):
    big = await _row(session, ledger, -5000)
    await add_parts(session, big, ledger.food, -100)
    await add_parts(session, big, ledger.gifts, -4900)
    middle = await _row(session, ledger, -300, category_id=ledger.food.id)
    tied = await _row(session, ledger, -900)
    await add_parts(session, tied, ledger.food, -200, -100)
    await add_parts(session, tied, ledger.gifts, -600)
    most = await _row(session, ledger, -700)
    await add_parts(session, most, ledger.food, -600)
    await add_parts(session, most, ledger.gifts, -100)
    await session.commit()

    seen: list[tuple[int, int]] = []
    token = None
    for _ in range(4):
        params = {"categoryId": ledger.food.id, "sort": "amount", "pageSize": 1}
        body = await _list(api, **params | ({"pageToken": token} if token else {}))
        assert (body["totalCount"], body["sumMinor"]) == (4, -1300)
        seen += [(row["id"], row["matchingMinor"]) for row in body["items"]]
        token = body["nextPageToken"]

    assert token is None
    assert seen[0] == (most.id, -600)
    assert sorted(seen[1:3]) == sorted([(middle.id, -300), (tied.id, -300)])
    assert seen[3] == (big.id, -100)


async def test_text_finds_a_memo_and_keeps_the_whole_transaction(api, session, ledger):
    bought = await _three_parts(session, ledger)
    await _row(session, ledger, -50, description="100 THINGS")
    await session.commit()

    plain = await _list(api, q="BIRTHDAY")
    narrowed = await _list(api, q="birthday", categoryId=ledger.food.id)
    literal = await _list(api, q="100%")

    assert [row["id"] for row in plain["items"]] == [bought.id]
    assert (plain["sumMinor"], plain["totalCount"]) == (-1000, 1)
    assert [row["id"] for row in narrowed["items"]] == [bought.id]
    assert narrowed["sumMinor"] == -700
    assert [row["id"] for row in literal["items"]] == [bought.id]


async def test_the_export_writes_one_row_per_matching_line(api, session, ledger):
    bought = await _three_parts(session, ledger)
    single = await _row(
        session,
        ledger,
        -50,
        txn_date=date(2026, 1, 1),
        category_id=ledger.gifts.id,
        category_source="rule",
        note="n",
    )
    await session.commit()

    header, rows = await _export(api)
    listed = await _list(api)

    assert header == [
        "Date",
        "Account",
        "Merchant",
        "Description",
        "Category",
        "Category source",
        "Person",
        "Type",
        "Status",
        "Amount",
        "Currency",
        "Note",
        "Memo",
        "Transaction id",
        "Tags",
    ]
    shown = [
        (
            row["Transaction id"],
            row["Category"],
            row["Category source"],
            row["Person"],
            row["Amount"],
            row["Memo"],
            row["Note"],
        )
        for row in rows
    ]
    assert shown == [
        (str(bought.id), "Food", "manual", "Sam", "-6.00", "'=weekly 100% milk", ""),
        (str(bought.id), "Food", "manual", "Alex", "-1.00", "", ""),
        (str(bought.id), "Gifts", "manual", "Alex", "-3.00", "birthday", ""),
        (str(single.id), "Gifts", "rule", "Alex", "-0.50", "", "n"),
    ]
    assert sum(_minor(row["Amount"]) for row in rows) == listed["sumMinor"]

    _, narrowed = await _export(api, categoryId=ledger.food.id)
    matching = await _list(api, categoryId=ledger.food.id)

    assert [row["Amount"] for row in narrowed] == ["-6.00", "-1.00"]
    assert sum(_minor(row["Amount"]) for row in narrowed) == matching["sumMinor"]


async def test_the_detail_and_the_review_queue_carry_the_new_fields(
    api, session, ledger
):
    bought = await _three_parts(session, ledger)
    held = await _row(session, ledger, -80, status="review")
    await add_parts(session, held, ledger.food, -50)
    await add_parts(session, held, ledger.gifts, -30)
    await session.commit()

    detail = (await api.get(f"/v1/transactions/{bought.id}")).json()
    queue = (await api.get("/v1/review", params={"kind": "import_collision"})).json()

    assert (
        detail["transaction"]["isSplit"],
        detail["transaction"]["matchingMinor"],
    ) == (
        True,
        -1000,
    )
    (item,) = queue["items"]
    (row,) = item["transactions"]
    assert (row["isSplit"], row["matchingMinor"]) == (True, -80)


async def test_parts_of_another_household_are_not_listed(session, ledger):
    other = await make_household(session)
    stranger = await make_person(session, other)
    theirs = await make_category(session, other.id)
    bought = await _row(session, ledger, -1000)
    (part,) = await add_parts(session, bought, theirs, -1000, person=stranger)
    part.household_id = other.id
    part.memo = "hidden"
    await session.commit()

    async def found(**criteria) -> tuple[int, int]:
        text = criteria.pop("text", None)
        search = queries.TransactionSearch(
            MetricFilter(ledger.household.id, **criteria), text=text
        )
        page = await queries.transactions(session, search, 10, None)
        return page.total_count, page.sum_minor

    assert await found() == (1, -1000)
    assert await found(category_ids=frozenset({ledger.own.id})) == (1, -1000)
    assert await found(person_ids=frozenset({ledger.owner.id})) == (1, -1000)
    assert await found(person_ids=frozenset({stranger.id})) == (0, 0)
    assert await found(text="hidden") == (0, 0)
