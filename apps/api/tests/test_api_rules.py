"""Managing rules, and the categories and merchants they choose from."""

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_transaction,
)
from sqlalchemy import select

from spendlens_api.db.models import AuditEvent, ClassificationRule

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Seeded:
    pass


@pytest_asyncio.fixture
async def seeded(session):
    seeded = Seeded()
    seeded.household = await make_household(session)
    household_id = seeded.household.id
    account = await make_account(session, seeded.household)
    seeded.account = account
    seeded.food = await make_category(session, household_id, slug="food", name="Food")
    seeded.cafe = await make_category(
        session, household_id, slug="food/cafe", name="Cafe", parent_id=seeded.food.id
    )
    seeded.merchant = await make_merchant(
        session, household_id, canonical_name="Corner Cafe"
    )
    await make_merchant(session, household_id, canonical_name="Book 100% Shop")
    values = {"merchant_id": seeded.merchant.id}
    seeded.row = await make_transaction(session, account, **values)
    seeded.manual = await make_transaction(
        session,
        account,
        category_id=seeded.food.id,
        category_source="manual",
        **values,
    )
    await session.commit()
    return seeded


async def _category(session, row):
    await session.refresh(row)
    return row.category_id, row.category_source


async def _create(api, seeded, **values):
    body = {
        "categoryId": seeded.cafe.id,
        "conditions": {"merchantId": seeded.merchant.id},
    }
    return await api.post("/v1/rules", json=body | values)


async def test_a_new_rule_reclassifies_history_but_no_manual_row(api, session, seeded):
    response = await _create(api, seeded, name="Coffee")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changed"] == 1
    assert body["rule"]["name"] == "Coffee"
    assert body["rule"]["conditions"]["merchantId"] == seeded.merchant.id
    assert await _category(session, seeded.row) == (seeded.cafe.id, "rule")
    assert await _category(session, seeded.manual) == (seeded.food.id, "manual")
    events = await session.scalars(
        select(AuditEvent.actor).where(AuditEvent.entity_type == "classification_rule")
    )
    assert events.all() == ["web"]


async def test_rules_list_in_priority_order(api, seeded):
    first = (await _create(api, seeded)).json()["rule"]
    second = (await _create(api, seeded, priority=0)).json()["rule"]

    items = (await api.get("/v1/rules")).json()["items"]

    assert [item["id"] for item in items] == [second["id"], first["id"]]


async def test_changing_a_rule_reclassifies_and_counts(api, session, seeded):
    rule = (await _create(api, seeded)).json()["rule"]

    changed = await api.patch(
        f"/v1/rules/{rule['id']}", json={"categoryId": seeded.food.id}
    )

    assert changed.status_code == 200, changed.text
    assert changed.json()["changed"] == 1
    assert await _category(session, seeded.row) == (seeded.food.id, "rule")
    off = await api.patch(f"/v1/rules/{rule['id']}", json={"active": False})
    assert off.json()["changed"] == 1
    assert off.json()["rule"]["conditions"]["merchantId"] == seeded.merchant.id
    assert await _category(session, seeded.row) == (None, None)
    assert await _category(session, seeded.manual) == (seeded.food.id, "manual")


async def test_deleting_a_rule_reclassifies(api, session, seeded):
    rule = (await _create(api, seeded)).json()["rule"]

    response = await api.delete(f"/v1/rules/{rule['id']}")

    assert response.status_code == 200, response.text
    assert response.json() == {"changed": 1}
    assert await _category(session, seeded.row) == (None, None)
    assert (await session.scalars(select(ClassificationRule))).all() == []


@pytest.mark.parametrize(
    "values",
    [
        {"conditions": {}},
        {"conditions": {"descriptionContains": "  "}},
        {"conditions": {"merchantId": 999999}},
        {"conditions": {"accountId": 999999}},
        {"conditions": {"colour": "red"}},
        {"categoryId": 999999},
    ],
)
async def test_an_impossible_rule_is_refused(api, session, seeded, values):
    response = await _create(api, seeded, **values)

    assert response.status_code == 422, response.text
    assert (await session.scalars(select(ClassificationRule))).all() == []


async def test_a_rule_cannot_be_patched_to_match_everything(api, seeded):
    rule = (await _create(api, seeded)).json()["rule"]

    response = await api.patch(f"/v1/rules/{rule['id']}", json={"conditions": {}})

    assert response.status_code == 422


async def test_an_unknown_rule_is_not_found(api, seeded):
    assert (await api.patch("/v1/rules/999999", json={})).status_code == 404
    assert (await api.delete("/v1/rules/999999")).status_code == 404


async def test_categories_are_a_two_level_tree(api, seeded):
    body = (await api.get("/v1/categories")).json()

    (food,) = body["items"]
    assert (food["id"], food["slug"], food["name"]) == (seeded.food.id, "food", "Food")
    (cafe,) = food["children"]
    assert (cafe["id"], cafe["name"]) == (seeded.cafe.id, "Cafe")


@pytest.mark.parametrize(
    ("query", "names"),
    [
        ("cafe", ["Corner Cafe"]),
        ("100%", ["Book 100% Shop"]),
        ("", ["Book 100% Shop", "Corner Cafe"]),
        ("nowhere", []),
    ],
)
async def test_merchants_are_found_by_name(api, seeded, query, names):
    body = (await api.get("/v1/merchants", params={"q": query})).json()

    assert [item["name"] for item in body["items"]] == names


async def test_a_rule_names_its_merchant(api, seeded):
    created = (await _create(api, seeded)).json()["rule"]
    plain = (
        await _create(api, seeded, conditions={"descriptionContains": "tea"})
    ).json()["rule"]

    updated = await api.patch(f"/v1/rules/{created['id']}", json={"active": False})
    items = (await api.get("/v1/rules")).json()["items"]

    assert created["merchantName"] == "Corner Cafe"
    assert updated.json()["rule"]["merchantName"] == "Corner Cafe"
    assert plain["merchantName"] is None
    assert [item["merchantName"] for item in items] == ["Corner Cafe", None]
