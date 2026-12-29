"""Tags: managing them, putting them on rows and filtering by them."""

import csv
import io
from datetime import date

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_household,
    make_merchant,
    make_tag,
    make_transaction,
    tag_transaction,
)
from sqlalchemy import select

from spendlens_api.analytics.filters import MetricFilter
from spendlens_api.db.models import AuditEvent, Tag, TransactionTag
from spendlens_api.ledger import corrections, queries
from spendlens_api.ledger.corrections import Correction

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Seeded:
    pass


@pytest_asyncio.fixture
async def seeded(session):
    seeded = Seeded()
    seeded.household = await make_household(session)
    seeded.account = await make_account(session, seeded.household)
    seeded.row = await make_transaction(session, seeded.account)
    seeded.other = await make_transaction(session, seeded.account, amount_minor=-2000)
    await session.commit()
    return seeded


async def _tag(session, seeded, name, *rows) -> Tag:
    tag = await make_tag(
        session, seeded.household.id, name=name, slug=name.lower().replace(" ", "-")
    )
    for row in rows:
        await tag_transaction(session, row, tag)
    await session.commit()
    return tag


async def _events(session, entity_type="tag") -> list[AuditEvent]:
    found = await session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == entity_type)
        .order_by(AuditEvent.id)
    )
    return list(found)


async def _links(session) -> set[tuple[int, int]]:
    rows = await session.execute(
        select(TransactionTag.transaction_id, TransactionTag.tag_id)
    )
    return set(rows.tuples().all())


async def _listed(api) -> list[dict]:
    response = await api.get("/v1/tags")
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def _patch(api, row, **body):
    return await api.patch(f"/v1/transactions/{row.id}", json=body)


def _names(body) -> list[str]:
    return [tag["name"] for tag in body["tags"]]


async def test_tags_are_listed_by_name_with_their_counts(api, session, seeded):
    review = await make_transaction(session, seeded.account, status="review")
    await _tag(session, seeded, "beach")
    await _tag(session, seeded, "Alps", seeded.row, review)
    await _tag(session, seeded, "Car", seeded.other)

    items = await _listed(api)

    assert [(t["name"], t["transactionCount"]) for t in items] == [
        ("Alps", 2),
        ("beach", 0),
        ("Car", 1),
    ]
    alps = items[0]
    listed = await api.get("/v1/transactions", params={"tagId": alps["id"]})
    assert listed.json()["totalCount"] == 2


async def test_a_tag_is_created_renamed_and_deleted(api, session, seeded):
    created = await api.post("/v1/tags", json={"name": " Trip: Hawaii 2026! "})

    assert created.status_code == 200, created.text
    tag = created.json()
    assert tag == {
        "id": tag["id"],
        "name": "Trip: Hawaii 2026!",
        "slug": "trip-hawaii-2026",
        "transactionCount": 0,
    }

    renamed = await api.patch(f"/v1/tags/{tag['id']}", json={"name": "Maui"})

    assert renamed.status_code == 200, renamed.text
    assert renamed.json() == tag | {"name": "Maui", "slug": "maui"}

    deleted = await api.delete(f"/v1/tags/{tag['id']}")

    assert deleted.status_code == 204
    assert deleted.content == b""
    assert await _listed(api) == []
    first = {"name": "Trip: Hawaii 2026!", "slug": "trip-hawaii-2026"}
    second = {"name": "Maui", "slug": "maui"}
    events = await _events(session)
    assert [(e.entity_id, e.actor, e.before, e.after) for e in events] == [
        (tag["id"], "web", None, first),
        (tag["id"], "web", first, second),
        (tag["id"], "web", second | {"transaction_ids": []}, None),
    ]


@pytest.mark.parametrize("name", ["", "!!!", "HAWAII trip", None])
async def test_a_name_without_a_slug_or_with_anothers_is_refused(
    api, session, seeded, name
):
    await _tag(session, seeded, "Hawaii Trip")
    car = await _tag(session, seeded, "Car")
    before = await _listed(api)

    for response in (
        await api.post("/v1/tags", json={"name": name}),
        await api.patch(f"/v1/tags/{car.id}", json={"name": name}),
    ):
        assert response.status_code == 422, response.text
        if name == "HAWAII trip":
            assert "Hawaii Trip" in response.text

    assert await _listed(api) == before
    assert await _events(session) == []


async def test_a_tag_may_change_its_capitals(api, session, seeded):
    tag = await _tag(session, seeded, "Car")

    for _ in range(2):
        response = await api.patch(f"/v1/tags/{tag.id}", json={"name": "CAR"})
        assert response.status_code == 200, response.text
        assert response.json()["name"] == "CAR"

    (event,) = await _events(session)
    assert event.before == {"name": "Car", "slug": "car"}
    assert event.after == {"name": "CAR", "slug": "car"}


async def test_an_unknown_tag_is_not_found(api, seeded):
    assert (await api.patch("/v1/tags/999999", json={"name": "x"})).status_code == 404
    assert (await api.delete("/v1/tags/999999")).status_code == 404


async def test_tag_ids_replace_the_tags_of_a_row(api, session, seeded):
    beach = await _tag(session, seeded, "beach")
    alps = await _tag(session, seeded, "Alps")
    car = await _tag(session, seeded, "Car")

    response = await _patch(api, seeded.row, tagIds=[beach.id, alps.id, beach.id])

    assert response.status_code == 200, response.text
    assert response.json()["transaction"]["tags"] == [
        {"id": alps.id, "name": "Alps"},
        {"id": beach.id, "name": "beach"},
    ]
    assert response.json()["reclassified"] == 0
    response = await _patch(api, seeded.row, tagIds=[car.id])
    assert _names(response.json()["transaction"]) == ["Car"]
    response = await _patch(api, seeded.row, note="hire")
    assert _names(response.json()["transaction"]) == ["Car"]
    response = await _patch(api, seeded.row, tagIds=[])
    assert response.json()["transaction"]["tags"] == []

    events = await _events(session, "transaction")
    assert [(e.before, e.after) for e in events] == [
        ({"tags": []}, {"tags": ["Alps", "beach"]}),
        ({"tags": ["Alps", "beach"]}, {"tags": ["Car"]}),
        ({"note": None}, {"note": "hire"}),
        ({"tags": ["Car"]}, {"tags": []}),
    ]


async def test_setting_the_same_tags_writes_no_event(api, session, seeded):
    tag = await _tag(session, seeded, "Car", seeded.row)

    response = await _patch(api, seeded.row, tagIds=[tag.id])

    assert response.status_code == 200, response.text
    assert await _events(session, "transaction") == []


async def test_refused_tag_ids_change_nothing(api, session, seeded):
    tag = await _tag(session, seeded, "Car", seeded.row)
    other = await _tag(session, seeded, "Alps")

    for body in (
        {"tagIds": [other.id, 999999], "note": "hire"},
        {"tagIds": None, "note": "hire"},
    ):
        response = await _patch(api, seeded.row, **body)
        assert response.status_code == 422, response.text

    await session.refresh(seeded.row)
    assert seeded.row.note is None
    assert await _links(session) == {(seeded.row.id, tag.id)}
    assert await _events(session, "transaction") == []


async def test_deleting_a_tag_takes_it_off_its_rows(api, session, seeded):
    gone = await _tag(session, seeded, "Car", seeded.row, seeded.other)
    kept = await _tag(session, seeded, "Alps", seeded.row, seeded.other)

    response = await api.delete(f"/v1/tags/{gone.id}")

    assert response.status_code == 204, response.text
    assert await _links(session) == {
        (seeded.row.id, kept.id),
        (seeded.other.id, kept.id),
    }
    (event,) = (await session.scalars(select(AuditEvent))).all()
    assert (event.entity_type, event.entity_id) == ("tag", gone.id)
    assert event.before == {
        "name": "Car",
        "slug": "car",
        "transaction_ids": sorted([seeded.row.id, seeded.other.id]),
    }
    assert event.after is None


async def test_list_detail_and_export_carry_tags(api, session, seeded):
    await _tag(session, seeded, "beach", seeded.row)
    await _tag(session, seeded, "Alps", seeded.row)
    formula = await make_transaction(session, seeded.account)
    await _tag(session, seeded, "=1+1", formula)

    listed = (await api.get("/v1/transactions")).json()["items"]
    by_id = {item["id"]: item for item in listed}
    assert _names(by_id[seeded.row.id]) == ["Alps", "beach"]
    assert by_id[seeded.other.id]["tags"] == []
    detail = (await api.get(f"/v1/transactions/{seeded.row.id}")).json()
    assert _names(detail["transaction"]) == ["Alps", "beach"]

    exported = await api.get("/v1/transactions/export.csv")
    header, *rows = list(csv.reader(io.StringIO(exported.text)))
    assert header[-1] == "Tags"
    assert sorted(row[-1] for row in rows) == ["", "'=1+1", "Alps; beach"]


async def test_a_row_with_two_of_the_tags_counts_once(api, session, seeded):
    first = await _tag(session, seeded, "Car", seeded.row)
    second = await _tag(session, seeded, "Alps", seeded.row)
    params = {"tagId": [first.id, second.id]}

    listed = (await api.get("/v1/transactions", params=params)).json()
    exported = await api.get("/v1/transactions/export.csv", params=params)
    summary = (await api.get("/v1/analytics/summary", params=params)).json()

    assert (listed["totalCount"], listed["sumMinor"]) == (1, -1000)
    assert len(list(csv.reader(io.StringIO(exported.text)))) == 2
    assert summary["current"]["grossSpendMinor"] == 1000


_ANALYTICS = {
    "summary": {},
    "breakdown": {"dimension": "account", "measure": "gross"},
    "trend": {"dimension": "account", "measure": "gross"},
    "recurring": {},
    "spikes": {},
    "fees": {},
    "changes": {"dimension": "account", "measure": "gross"},
    "pace": {},
    "monthly": {},
}


@pytest.mark.parametrize("path", _ANALYTICS)
async def test_every_analytics_endpoint_filters_by_tag(api, session, path):
    household = await make_household(session)
    tag = await make_tag(session, household.id)
    accounts = []
    for name, monthly, fee, large in (
        ("first", -1000, -500, -100000),
        ("second", -3000, -700, -200000),
    ):
        account = await make_account(session, household, display_name=name)
        merchant = await make_merchant(session, household.id)
        rows = [
            await make_transaction(
                session,
                account,
                merchant_id=merchant.id,
                txn_date=date(2026, month, 15),
                amount_minor=monthly,
            )
            for month in range(1, 7)
        ]
        rows.append(
            await make_transaction(
                session,
                account,
                transaction_type="fee",
                txn_date=date(2026, 5, 3),
                amount_minor=fee,
            )
        )
        rows.append(
            await make_transaction(
                session, account, txn_date=date(2026, 6, 20), amount_minor=large
            )
        )
        if not accounts:
            for row in rows:
                await tag_transaction(session, row, tag)
        accounts.append(account)
    await session.commit()

    async def answer(**params):
        response = await api.get(
            f"/v1/analytics/{path}",
            params=_ANALYTICS[path] | {"to": "2026-06-30"} | params,
        )
        assert response.status_code == 200, response.text
        return response.json()

    tagged = await answer(tagId=tag.id)

    assert tagged == await answer(accountId=accounts[0].id)
    assert tagged != await answer()


async def test_discarding_a_tagged_row_keeps_the_tag(api, session, seeded):
    row = await make_transaction(session, seeded.account, status="review")
    await _tag(session, seeded, "Car", row)

    response = await api.post(f"/v1/transactions/{row.id}/discard")

    assert response.status_code == 204, response.text
    assert await _links(session) == set()
    assert [(t["name"], t["transactionCount"]) for t in await _listed(api)] == [
        ("Car", 0)
    ]
    (event,) = await _events(session, "transaction")
    assert event.before["tags"] == ["Car"]


async def test_another_households_tags_are_unknown(session, seeded):
    other = await make_household(session)
    account = await make_account(session, other)
    row = await make_transaction(session, account)
    tag = await make_tag(session, other.id)
    await tag_transaction(session, row, tag)
    await session.commit()
    household_id = seeded.household.id

    assert await queries.tags(session, household_id) == []
    with pytest.raises(corrections.UnknownTag):
        await corrections.rename_tag(session, household_id, tag.id, "x")
    with pytest.raises(corrections.UnknownTag):
        await corrections.delete_tag(session, household_id, tag.id)
    with pytest.raises(corrections.InvalidCorrection):
        await corrections.correct_transaction(
            session,
            household_id,
            seeded.row.id,
            Correction(tag_ids=frozenset({tag.id})),
        )
    with pytest.raises(corrections.UnknownTransaction):
        await corrections.correct_transaction(
            session, household_id, row.id, Correction(tag_ids=frozenset())
        )
    search = queries.TransactionSearch(
        MetricFilter(household_id=household_id, tag_ids=frozenset({tag.id}))
    )
    assert await queries.all_transactions(session, search) == []
