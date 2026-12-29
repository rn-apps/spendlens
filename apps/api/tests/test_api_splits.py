"""Splitting a transaction into parts, and what a split locks."""

from pathlib import Path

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
from sqlalchemy import select

from spendlens_api.db.models import AuditEvent, Transaction, TransactionAllocation
from spendlens_api.ledger import corrections
from spendlens_api.ledger.classify import unclassified_review_items
from spendlens_api.ledger.transfers import run_matching

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

CSV = Path(__file__).parent / "fixtures" / "chase" / "card-2026-10.csv"


class Seeded:
    pass


@pytest_asyncio.fixture
async def seeded(session):
    seeded = Seeded()
    seeded.household = await make_household(session)
    seeded.owner = await make_person(session, seeded.household, display_name="Owner")
    seeded.member = await make_person(session, seeded.household, display_name="Sam")
    seeded.external = await make_person(
        session, seeded.household, display_name="Friend", kind="external"
    )
    seeded.account = await make_account(
        session, seeded.household, seeded.owner, institution="chase", last4="1234"
    )
    seeded.food = await make_category(session, seeded.household.id, name="Food")
    seeded.gifts = await make_category(session, seeded.household.id, name="Gifts")
    seeded.row = await make_transaction(session, seeded.account)
    await session.commit()
    return seeded


def _part(amount_minor, category, **values):
    return {"amountMinor": amount_minor, "categoryId": category.id} | values


async def _split(api, row, *parts):
    return await api.put(
        f"/v1/transactions/{row.id}/allocations", json={"allocations": list(parts)}
    )


async def _ok(api, row, *parts) -> list[dict]:
    response = await _split(api, row, *parts)
    assert response.status_code == 200, response.text
    return response.json()["allocations"]


async def _detail(api, row) -> dict:
    response = await api.get(f"/v1/transactions/{row.id}")
    assert response.status_code == 200, response.text
    return response.json()


async def _events(session) -> list[AuditEvent]:
    found = await session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "transaction")
        .order_by(AuditEvent.id)
    )
    events = list(found)
    await session.commit()
    return events


async def _stored(session) -> list[tuple[int, int, int]]:
    rows = await session.execute(
        select(
            TransactionAllocation.id,
            TransactionAllocation.transaction_id,
            TransactionAllocation.amount_minor,
        ).order_by(TransactionAllocation.id)
    )
    found = list(rows.tuples())
    await session.commit()
    return found


def _audited(amount_minor, category, person=None, memo=None):
    return {
        "amount_minor": amount_minor,
        "category_id": category.id,
        "person_id": None if person is None else person.id,
        "memo": memo,
        "tags": [],
    }


async def test_a_split_is_stored_returned_and_audited(api, session, seeded):
    food, gifts = seeded.food, seeded.gifts

    response = await _split(
        api,
        seeded.row,
        _part(-750, food, personId=seeded.member.id, memo="  cake "),
        _part(-250, gifts, memo="  "),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    first, second = body["allocations"]
    assert first == {
        "id": first["id"],
        "amountMinor": -750,
        "categoryId": food.id,
        "categoryName": "Food",
        "personId": seeded.member.id,
        "personName": "Sam",
        "memo": "cake",
        "tags": [],
    }
    assert second == {
        "id": second["id"],
        "amountMinor": -250,
        "categoryId": gifts.id,
        "categoryName": "Gifts",
        "personId": None,
        "personName": "Owner",
        "memo": None,
        "tags": [],
    }
    assert body["transaction"]["categoryId"] is None
    detail = await _detail(api, seeded.row)
    assert detail["allocations"] == body["allocations"]
    (event,) = await _events(session)
    assert (event.entity_id, event.actor) == (seeded.row.id, "web")
    assert event.before == {"allocations": []}
    assert event.after == {
        "allocations": [
            _audited(-750, food, seeded.member, "cake"),
            _audited(-250, gifts),
        ]
    }


async def test_a_new_split_replaces_the_old_and_an_empty_list_removes_it(
    api, session, seeded
):
    old = await _ok(
        api, seeded.row, _part(-750, seeded.food), _part(-250, seeded.gifts)
    )

    new = await _ok(
        api, seeded.row, _part(-100, seeded.gifts), _part(-900, seeded.food)
    )

    assert [part["amountMinor"] for part in new] == [-100, -900]
    assert {part["id"] for part in new}.isdisjoint(part["id"] for part in old)
    assert len(await _stored(session)) == 2
    assert await _ok(api, seeded.row) == []
    assert await _stored(session) == []
    events = await _events(session)
    assert len(events) == 3
    assert events[-1].before == {
        "allocations": [_audited(-100, seeded.gifts), _audited(-900, seeded.food)]
    }
    assert events[-1].after == {"allocations": []}


async def test_the_same_parts_again_write_nothing(api, session, seeded):
    parts = (_part(-750, seeded.food, memo="cake"), _part(-250, seeded.gifts))
    first = await _ok(api, seeded.row, *parts)

    assert await _ok(api, seeded.row, *parts) == first
    assert len(await _events(session)) == 1
    other = await make_transaction(session, seeded.account)
    await session.commit()
    assert await _ok(api, other) == []
    assert len(await _events(session)) == 1


async def test_one_part_may_give_the_whole_amount_to_another_member(api, seeded):
    (part,) = await _ok(
        api, seeded.row, _part(-1000, seeded.food, personId=seeded.member.id)
    )

    assert (part["personId"], part["personName"]) == (seeded.member.id, "Sam")


@pytest.mark.parametrize(("kind", "amount"), [("refund", 1000), ("income", 250000)])
async def test_a_refund_and_an_income_can_be_split(api, session, seeded, kind, amount):
    row = await make_transaction(
        session, seeded.account, transaction_type=kind, amount_minor=amount
    )
    await session.commit()

    parts = await _ok(
        api, row, _part(amount - 100, seeded.food), _part(100, seeded.gifts)
    )

    assert [part["amountMinor"] for part in parts] == [amount - 100, 100]


_REFUSED = {
    "zero": lambda s: [_part(-1000, s.food), _part(0, s.gifts)],
    "other sign": lambda s: [_part(-1500, s.food), _part(500, s.gifts)],
    "short": lambda s: [_part(-750, s.food)],
    "over": lambda s: [_part(-1000, s.food), _part(-250, s.gifts)],
    "unknown category": lambda s: [{"amountMinor": -1000, "categoryId": 999999}],
    "unknown person": lambda s: [_part(-1000, s.food, personId=999999)],
    "external person": lambda s: [_part(-1000, s.food, personId=s.external.id)],
}


@pytest.mark.parametrize("case", _REFUSED)
async def test_a_refused_split_changes_nothing(api, session, seeded, case):
    await _ok(api, seeded.row, _part(-600, seeded.food), _part(-400, seeded.gifts))
    stored, events = await _stored(session), len(await _events(session))

    response = await _split(api, seeded.row, *_REFUSED[case](seeded))

    assert response.status_code == 422, response.text
    if case in ("short", "over"):
        assert "2.50" in response.json()["detail"]
    assert await _stored(session) == stored
    assert len(await _events(session)) == events


@pytest.mark.parametrize("kind", ["card_payment", "transfer", "adjustment", "other"])
async def test_a_type_without_a_category_cannot_be_split(api, session, seeded, kind):
    row = await make_transaction(session, seeded.account, transaction_type=kind)
    await session.commit()

    response = await _split(api, row, _part(-1000, seeded.food))

    assert response.status_code == 422, response.text
    assert await _stored(session) == []
    assert await _events(session) == []
    assert await _ok(api, row) == []


async def test_category_and_type_are_locked_while_split(api, session, seeded):
    seeded.row.category_id = seeded.food.id
    seeded.row.category_source = "manual"
    await session.commit()
    await _ok(api, seeded.row, _part(-1000, seeded.gifts))
    url = f"/v1/transactions/{seeded.row.id}"

    for change in (
        {"categoryId": seeded.gifts.id},
        {"categoryId": seeded.food.id},
        {"transactionType": "fee"},
        {"transactionType": "purchase"},
    ):
        response = await api.patch(url, json=change | {"note": "not saved"})
        assert response.status_code == 422, response.text

    detail = (await _detail(api, seeded.row))["transaction"]
    assert detail["note"] is None
    assert detail["categoryId"] == seeded.food.id
    assert detail["transactionType"] == "purchase"
    assert len(await _events(session)) == 1
    for change in ({"note": "kept"}, {"tagIds": []}):
        response = await api.patch(url, json=change)
        assert response.status_code == 200, response.text
    await _ok(api, seeded.row)
    response = await api.patch(
        url, json={"categoryId": seeded.gifts.id, "transactionType": "fee"}
    )
    assert response.status_code == 200, response.text


async def test_removing_a_split_brings_back_the_own_category(api, session, seeded):
    seeded.row.category_id = seeded.food.id
    seeded.row.category_source = "manual"
    await session.commit()
    await _ok(api, seeded.row, _part(-1000, seeded.gifts))
    split = (await _detail(api, seeded.row))["transaction"]
    assert split["categoryId"] == seeded.food.id

    await _ok(api, seeded.row)

    detail = await _detail(api, seeded.row)
    assert detail["transaction"]["categoryId"] == seeded.food.id
    assert detail["transaction"]["categorySource"] == "manual"
    assert detail["allocations"] == []


async def test_reclassifying_leaves_the_parts_alone(api, session, seeded):
    merchant = await make_merchant(session, seeded.household.id)
    split = await make_transaction(session, seeded.account, merchant_id=merchant.id)
    other = await make_transaction(session, seeded.account, merchant_id=merchant.id)
    await session.commit()
    parts = await _ok(api, split, _part(-600, seeded.food), _part(-400, seeded.gifts))

    ruled = await api.post(
        "/v1/rules",
        json={
            "categoryId": seeded.gifts.id,
            "conditions": {"merchantId": merchant.id},
        },
    )
    assert ruled.status_code == 200, ruled.text
    applied = await api.patch(
        f"/v1/transactions/{other.id}",
        json={"categoryId": seeded.food.id, "applyTo": "merchant"},
    )
    assert applied.status_code == 200, applied.text

    detail = await _detail(api, split)
    assert detail["allocations"] == parts
    assert detail["transaction"]["transactionType"] == "purchase"


async def test_transfer_matching_and_a_reimport_leave_a_split_alone(
    api, session, seeded
):
    checking, savings = [
        await make_account(
            session, seeded.household, seeded.owner, account_type=account_type
        )
        for account_type in ("checking", "savings")
    ]
    bought = await make_transaction(session, checking, amount_minor=-5000)
    await make_transaction(
        session, savings, amount_minor=5000, transaction_type="other"
    )
    await session.commit()
    parts = await _ok(api, bought, _part(-5000, seeded.food))

    assert await run_matching(session, seeded.household.id) == []
    await session.commit()

    detail = await _detail(api, bought)
    assert detail["transaction"]["transactionType"] == "purchase"
    assert detail["allocations"] == parts

    async def upload(data):
        response = await api.post(
            "/v1/imports",
            data={"accountId": str(seeded.account.id)},
            files={"file": ("card.csv", data)},
        )
        assert response.status_code == 200, response.text
        return response.json()

    await upload(CSV.read_bytes())
    row = await session.scalar(
        select(Transaction).where(Transaction.description == "MAPLE COFFEE HOUSE")
    )
    await session.commit()
    imported = await _ok(api, row, _part(-1234, seeded.food))
    # Other bytes, the same rows: the file is read again.
    header, *lines = CSV.read_bytes().splitlines(keepends=True)
    again = await upload(header + b"".join(reversed(lines)))

    assert (again["outcome"], again["rowsNew"]) == ("imported", 0)
    detail = await _detail(api, row)
    assert detail["transaction"]["transactionType"] == "purchase"
    assert detail["transaction"]["amountMinor"] == -1234
    assert detail["allocations"] == imported


async def test_a_split_row_is_not_unclassified(api, session, seeded):
    async def queued() -> tuple[int, set[int]]:
        response = await api.get("/v1/review")
        assert response.status_code == 200, response.text
        shown = {
            row["id"]
            for item in response.json()["items"]
            if item["kind"] == "unclassified"
            for row in item["transactions"]
        }
        listed = await unclassified_review_items(session, seeded.household.id)
        await session.commit()
        assert {item.transaction_ids[0] for item in listed} == shown
        return response.json()["counts"].get("unclassified", 0), shown

    assert await queued() == (1, {seeded.row.id})

    await _ok(api, seeded.row, _part(-1000, seeded.food))
    assert await queued() == (0, set())

    await _ok(api, seeded.row)
    assert await queued() == (1, {seeded.row.id})


async def test_discarding_a_split_row_keeps_its_parts_in_the_audit_event(
    api, session, seeded
):
    row = await make_transaction(session, seeded.account, status="review")
    await session.commit()
    await _ok(api, row, _part(-600, seeded.food), _part(-400, seeded.gifts))

    response = await api.post(f"/v1/transactions/{row.id}/discard")

    assert response.status_code == 204, response.text
    assert await _stored(session) == []
    event = (await _events(session))[-1]
    assert event.after is None
    assert event.before["allocations"] == [
        _audited(-600, seeded.food),
        _audited(-400, seeded.gifts),
    ]


async def test_an_unknown_transaction_is_not_found(api, seeded):
    response = await api.put(
        "/v1/transactions/999999/allocations", json={"allocations": []}
    )

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == "no transaction has id 999999"


async def test_another_household_is_unknown(session, seeded):
    # Only here: the application serves a database with one household.
    other = await make_household(session)
    category = await make_category(session, other.id)
    person = await make_person(session, other)
    row = await make_transaction(session, await make_account(session, other))
    await add_parts(session, row, category, -1000)
    await session.commit()
    household_id = seeded.household.id

    async def split(row_id, category_id, person_id=None):
        part = corrections.Part(-1000, category_id, person_id, None)
        await corrections.split_transaction(session, household_id, row_id, [part])

    with pytest.raises(corrections.UnknownTransaction):
        await split(row.id, seeded.food.id)
    with pytest.raises(corrections.InvalidCorrection):
        await split(seeded.row.id, category.id)
    with pytest.raises(corrections.InvalidCorrection):
        await split(seeded.row.id, seeded.food.id, person.id)
    assert [(txn, amount) for _, txn, amount in await _stored(session)] == [
        (row.id, -1000)
    ]
