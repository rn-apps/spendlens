"""Tags on the parts of a split transaction."""

import csv
import io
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
    make_tag,
    make_transaction,
    tag_part,
    tag_transaction,
)
from sqlalchemy import select

from spendlens_api.analytics.definitions import OUTFLOW_TYPES, REFUND_TYPES
from spendlens_api.db.models import AllocationTag, AuditEvent, Tag
from spendlens_api.ledger import corrections

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Seeded:
    pass


@pytest_asyncio.fixture
async def seeded(session):
    seeded = Seeded()
    seeded.household = await make_household(session)
    seeded.owner = await make_person(session, seeded.household, display_name="Owner")
    seeded.member = await make_person(session, seeded.household, display_name="Sam")
    seeded.account = await make_account(session, seeded.household, seeded.owner)
    seeded.food = await make_category(session, seeded.household.id, name="Food")
    seeded.gifts = await make_category(session, seeded.household.id, name="Gifts")
    seeded.row = await make_transaction(session, seeded.account)
    await session.commit()
    return seeded


async def _tag(session, seeded, name) -> Tag:
    tag = await make_tag(
        session, seeded.household.id, name=name, slug=name.lower().replace(" ", "-")
    )
    await session.commit()
    return tag


def _part(amount_minor, category, *tags, **values):
    part = {"amountMinor": amount_minor, "categoryId": category.id} | values
    return part | ({"tagIds": [tag.id for tag in tags]} if tags else {})


async def _split(api, row, *parts):
    return await api.put(
        f"/v1/transactions/{row.id}/allocations", json={"allocations": list(parts)}
    )


async def _ok(api, row, *parts) -> list[dict]:
    response = await _split(api, row, *parts)
    assert response.status_code == 200, response.text
    return response.json()["allocations"]


def _names(part) -> list[str]:
    return [tag["name"] for tag in part["tags"]]


async def _events(session, entity_type="transaction") -> list[AuditEvent]:
    found = await session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == entity_type)
        .order_by(AuditEvent.id)
    )
    events = list(found)
    await session.commit()
    return events


async def _links(session) -> set[tuple[int, int]]:
    rows = await session.execute(
        select(AllocationTag.allocation_id, AllocationTag.tag_id)
    )
    found = set(rows.tuples().all())
    await session.commit()
    return found


def _audited_tags(event, side="after") -> list[list[str]]:
    return [part["tags"] for part in getattr(event, side)["allocations"]]


async def _list(api, **params) -> dict:
    response = await api.get("/v1/transactions", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _export(api, **params) -> list[dict[str, str]]:
    response = await api.get("/v1/transactions/export.csv", params=params)
    assert response.status_code == 200, response.text
    return list(csv.DictReader(io.StringIO(response.text)))


async def _analytics(api, path, **params) -> dict:
    response = await api.get(f"/v1/analytics/{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _two_parts(session, seeded, row=None):
    """-600 of food for Sam and -400 of gifts for the owner."""
    row = row or seeded.row
    (first,) = await add_parts(session, row, seeded.food, -600, person=seeded.member)
    (second,) = await add_parts(session, row, seeded.gifts, -400)
    await session.commit()
    return first, second


async def test_the_tags_of_a_part_are_stored_returned_and_audited(api, session, seeded):
    beach = await _tag(session, seeded, "beach")
    alps = await _tag(session, seeded, "Alps")

    first, second = await _ok(
        api,
        seeded.row,
        _part(-750, seeded.food, beach, alps, beach),
        _part(-250, seeded.gifts),
    )

    assert first["tags"] == [
        {"id": alps.id, "name": "Alps"},
        {"id": beach.id, "name": "beach"},
    ]
    assert second["tags"] == []
    detail = (await api.get(f"/v1/transactions/{seeded.row.id}")).json()
    assert detail["allocations"] == [first, second]
    assert detail["transaction"]["tags"] == []
    assert await _links(session) == {(first["id"], alps.id), (first["id"], beach.id)}
    (event,) = await _events(session)
    assert event.before == {"allocations": []}
    assert _audited_tags(event) == [["Alps", "beach"], []]


async def test_replacing_the_parts_replaces_their_tags(api, session, seeded):
    beach = await _tag(session, seeded, "beach")
    alps = await _tag(session, seeded, "Alps")
    await _ok(api, seeded.row, _part(-1000, seeded.food, beach))

    (part,) = await _ok(api, seeded.row, _part(-1000, seeded.food, alps))
    assert _names(part) == ["Alps"]
    assert await _links(session) == {(part["id"], alps.id)}

    (part,) = await _ok(api, seeded.row, _part(-1000, seeded.food, tagIds=[]))
    assert part["tags"] == []
    assert await _links(session) == set()

    await _ok(api, seeded.row, _part(-1000, seeded.food, beach))
    (part,) = await _ok(api, seeded.row, _part(-1000, seeded.food))
    assert part["tags"] == []
    assert await _links(session) == set()


async def test_the_same_tags_again_write_nothing_and_other_tags_are_a_change(
    api, session, seeded
):
    beach = await _tag(session, seeded, "beach")
    alps = await _tag(session, seeded, "Alps")
    first = await _ok(api, seeded.row, _part(-1000, seeded.food, beach, alps))

    again = await _ok(api, seeded.row, _part(-1000, seeded.food, alps, beach, alps))

    assert again == first
    assert len(await _events(session)) == 1

    (part,) = await _ok(api, seeded.row, _part(-1000, seeded.food, alps))

    assert _names(part) == ["Alps"]
    events = await _events(session)
    assert len(events) == 2
    assert _audited_tags(events[-1], "before") == [["Alps", "beach"]]
    assert _audited_tags(events[-1]) == [["Alps"]]


@pytest.mark.parametrize("tag_ids", [[999999], None])
async def test_refused_tags_change_nothing(api, session, seeded, tag_ids):
    tag = await _tag(session, seeded, "Car")
    (stored,) = await _ok(api, seeded.row, _part(-1000, seeded.food, tag))

    response = await _split(api, seeded.row, _part(-1000, seeded.gifts, tagIds=tag_ids))

    assert response.status_code == 422, response.text
    assert await _links(session) == {(stored["id"], tag.id)}
    assert len(await _events(session)) == 1


async def test_a_tag_filter_counts_the_tagged_parts(api, session, seeded):
    tag = await _tag(session, seeded, "Alps")
    first, _ = await _two_parts(session, seeded)
    await tag_part(session, first, tag)
    await make_transaction(session, seeded.account, amount_minor=-50)
    await session.commit()
    params = {"tagId": tag.id}

    summary = await _analytics(api, "summary", **params)
    assert summary["current"]["grossSpendMinor"] == 600
    for dimension, label in (("category", "Food"), ("person", "Sam")):
        body = await _analytics(
            api, "breakdown", dimension=dimension, measure="gross", **params
        )
        assert [(i["label"], i["amountMinor"]) for i in body["items"]] == [(label, 600)]
    listed = await _list(api, **params)
    assert (listed["totalCount"], listed["sumMinor"]) == (1, -600)
    (row,) = listed["items"]
    assert (row["matchingMinor"], row["amountMinor"]) == (-600, -1000)
    assert row["tags"] == []
    assert [line["Amount"] for line in await _export(api, **params)] == ["-6.00"]


async def test_a_part_with_the_tag_twice_counts_once(api, session, seeded):
    first_tag = await _tag(session, seeded, "Alps")
    second_tag = await _tag(session, seeded, "Car")
    first, _ = await _two_parts(session, seeded)
    await tag_part(session, first, first_tag, second_tag)
    await tag_transaction(session, seeded.row, first_tag)
    await session.commit()
    params = {"tagId": [first_tag.id, second_tag.id]}

    listed = await _list(api, **params)
    summary = await _analytics(api, "summary", **params)

    assert (listed["totalCount"], listed["sumMinor"]) == (1, -1000)
    assert summary["current"]["grossSpendMinor"] == 1000
    assert len(await _export(api, **params)) == 2


async def test_a_tag_on_the_whole_covers_every_part(api, session, seeded):
    tag = await _tag(session, seeded, "Alps")
    await _two_parts(session, seeded)
    await tag_transaction(session, seeded.row, tag)
    await session.commit()

    listed = await _list(api, tagId=tag.id)

    assert (listed["totalCount"], listed["sumMinor"]) == (1, -1000)
    assert len(await _export(api, tagId=tag.id)) == 2


async def test_a_tag_a_category_and_a_person_must_match_the_same_part(
    api, session, seeded
):
    tag = await _tag(session, seeded, "Alps")
    first, _ = await _two_parts(session, seeded)
    await tag_part(session, first, tag)
    await session.commit()

    async def found(**params) -> tuple[int, int]:
        body = await _list(api, tagId=tag.id, **params)
        return body["totalCount"], body["sumMinor"]

    assert await found(categoryId=seeded.food.id) == (1, -600)
    assert await found(categoryId=seeded.gifts.id) == (0, 0)
    assert await found(personId=seeded.member.id) == (1, -600)
    assert await found(personId=seeded.owner.id) == (0, 0)
    assert await found(categoryId=seeded.food.id, personId=seeded.member.id) == (
        1,
        -600,
    )


async def test_a_tagged_total_equals_its_list(api, session, seeded):
    tag = await _tag(session, seeded, "Alps")
    first, _ = await _two_parts(session, seeded)
    await tag_part(session, first, tag)
    whole = await make_transaction(
        session, seeded.account, amount_minor=-70, category_id=seeded.food.id
    )
    await tag_transaction(session, whole, tag)
    split_whole = await make_transaction(session, seeded.account, amount_minor=-300)
    await add_parts(session, split_whole, seeded.food, -100)
    await add_parts(session, split_whole, seeded.gifts, -200)
    await tag_transaction(session, split_whole, tag)
    refunded = await make_transaction(
        session, seeded.account, amount_minor=90, transaction_type="refund"
    )
    (back,) = await add_parts(session, refunded, seeded.food, 40)
    await add_parts(session, refunded, seeded.gifts, 50)
    await tag_part(session, back, tag)
    await session.commit()
    measures = {"gross": OUTFLOW_TYPES, "net": OUTFLOW_TYPES + REFUND_TYPES}

    for measure, types in measures.items():
        body = await _analytics(
            api, "breakdown", dimension="category", measure=measure, tagId=tag.id
        )
        assert body["items"]
        for figure in body["items"]:
            listed = await _list(
                api,
                categoryId=figure["key"],
                tagId=tag.id,
                type=list(types),
                status=["unassigned", "posted"],
            )
            assert listed["sumMinor"] == -figure["amountMinor"], (
                measure,
                figure["label"],
            )


async def test_a_subscription_shows_under_the_tag_of_a_part(api, session, seeded):
    tag = await _tag(session, seeded, "Alps")
    merchant = await make_merchant(
        session, seeded.household.id, canonical_name="STREAM"
    )
    charges = []
    for month in range(1, 7):
        charge = await make_transaction(
            session,
            seeded.account,
            txn_date=date(2026, month, 5),
            merchant_id=merchant.id,
        )
        charges.append(charge)
        if month % 2:
            await tag_transaction(session, charge, tag)
        else:
            (part,) = await add_parts(session, charge, seeded.food, -700)
            await add_parts(session, charge, seeded.gifts, -300)
            await tag_part(session, part, tag)
    await session.commit()

    (series,) = (await _analytics(api, "recurring", tagId=tag.id))["items"]

    assert series["typicalAmountMinor"] == 1000
    assert series["transactionIds"] == [charge.id for charge in charges]


async def test_the_export_joins_the_tags_of_the_line(api, session, seeded):
    beach = await _tag(session, seeded, "beach")
    alps = await _tag(session, seeded, "Alps")
    car = await _tag(session, seeded, "Car")
    first, _ = await _two_parts(session, seeded)
    await tag_part(session, first, beach, alps)
    await tag_transaction(session, seeded.row, car, beach)
    await session.commit()

    rows = await _export(api)

    assert [line["Tags"] for line in rows] == ["Alps; beach; Car", "beach; Car"]


async def test_a_tag_counts_a_transaction_once(api, session, seeded):
    tag = await _tag(session, seeded, "Alps")
    first, second = await _two_parts(session, seeded)
    await tag_part(session, first, tag)
    await tag_part(session, second, tag)
    await tag_transaction(session, seeded.row, tag)
    other = await make_transaction(session, seeded.account)
    (only,) = await add_parts(session, other, seeded.food, -1000)
    await tag_part(session, only, tag)
    await session.commit()

    (item,) = (await api.get("/v1/tags")).json()["items"]

    assert item["transactionCount"] == 2


async def test_deleting_a_tag_takes_it_off_parts(api, session, seeded):
    gone = await _tag(session, seeded, "Car")
    kept = await _tag(session, seeded, "Alps")
    whole = await make_transaction(session, seeded.account)
    first, second = await _two_parts(session, seeded)
    await tag_part(session, first, gone, kept)
    await tag_part(session, second, gone)
    await tag_transaction(session, seeded.row, gone)
    await tag_transaction(session, whole, gone)
    await session.commit()

    response = await api.delete(f"/v1/tags/{gone.id}")

    assert response.status_code == 204, response.text
    assert await _links(session) == {(first.id, kept.id)}
    (event,) = await _events(session, "tag")
    assert event.before["transaction_ids"] == sorted([seeded.row.id, whole.id])


async def test_discarding_a_split_row_keeps_the_part_tags_in_the_audit_event(
    api, session, seeded
):
    tag = await _tag(session, seeded, "Alps")
    row = await make_transaction(session, seeded.account, status="review")
    await session.commit()
    await _ok(api, row, _part(-600, seeded.food, tag), _part(-400, seeded.gifts))

    response = await api.post(f"/v1/transactions/{row.id}/discard")

    assert response.status_code == 204, response.text
    assert await _links(session) == set()
    event = (await _events(session))[-1]
    assert _audited_tags(event, "before") == [["Alps"], []]


async def test_another_households_tag_is_unknown(session, seeded):
    other = await make_household(session)
    tag = await make_tag(session, other.id)
    await session.commit()
    part = corrections.Part(-1000, seeded.food.id, None, None, frozenset({tag.id}))

    with pytest.raises(corrections.InvalidCorrection):
        await corrections.split_transaction(
            session, seeded.household.id, seeded.row.id, [part]
        )
    assert await _links(session) == set()
