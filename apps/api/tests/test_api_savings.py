"""The savings opportunities, detecting them again and moving their status."""

from datetime import date, timedelta

import pytest
import pytest_asyncio
from factories import make_transaction
from savings_data import make_subscribed

from spendlens_api.analytics.savings import detect_savings

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def seeded(session):
    seeded = await make_subscribed(session)
    await detect_savings(session, seeded.filter, {})
    await session.commit()
    return seeded


async def _listed(api) -> dict:
    response = await api.get("/v1/savings")
    assert response.status_code == 200, response.text
    return response.json()


async def _move(api, opportunity_id: int, status: str, note: str | None = None):
    return await api.patch(
        f"/v1/savings/{opportunity_id}", json={"status": status, "note": note}
    )


async def test_savings_are_ranked_with_the_counted_total(api, seeded):
    body = await _listed(api)

    assert body["currency"] == "USD"
    items = body["items"]
    effects = [item["estAnnualEffectMinor"] for item in items]
    assert effects == sorted(effects, reverse=True)
    assert body["totalMinor"] == sum(
        item["estAnnualEffectMinor"] for item in items if item["counted"]
    )
    (rise,) = [item for item in items if item["type"] == "price_increase"]
    assert rise["transactionIds"] == seeded.charge_ids
    assert (rise["status"], rise["statusNote"]) == ("proposed", None)
    assert rise["moves"] == ["accepted", "rejected"]
    assert rise["assumptions"] and rise["uncertainty"] == "medium"


async def test_refresh_detects_over_the_last_twelve_months(api, session):
    data = await make_subscribed(session)
    today = date.today()
    fees = [
        await make_transaction(
            session,
            data.account,
            txn_date=today - timedelta(days=age),
            posting_date=today - timedelta(days=age),
            transaction_type="fee",
            amount_minor=-700,
        )
        for age in (30, 400)
    ]
    await session.commit()

    response = await api.post("/v1/savings/refresh")

    assert response.status_code == 200, response.text
    (charged,) = [
        item for item in response.json()["items"] if item["type"] == "interest_and_fees"
    ]
    assert fees[0].id in charged["transactionIds"]
    assert fees[1].id not in charged["transactionIds"]
    assert await _listed(api) == response.json()


async def test_a_move_changes_the_status_and_the_total(api, seeded):
    before = await _listed(api)
    target = next(item for item in before["items"] if item["counted"])

    response = await _move(api, target["id"], "rejected", "no")

    assert response.status_code == 200, response.text
    after = await _listed(api)
    assert response.json() == after
    moved = next(item for item in after["items"] if item["id"] == target["id"])
    assert (moved["status"], moved["statusNote"]) == ("rejected", "no")
    assert moved["moves"] == ["proposed"]
    assert not moved["counted"]


async def test_a_move_that_is_not_allowed_is_a_409_problem(api, seeded):
    target = (await _listed(api))["items"][0]

    response = await _move(api, target["id"], "completed")

    assert response.status_code == 409, response.text
    assert response.headers["content-type"] == "application/problem+json"
    assert (await _listed(api))["items"][0]["status"] == "proposed"


async def test_an_unknown_opportunity_is_a_404_problem(api, seeded):
    response = await _move(api, 999_999, "accepted")

    assert response.status_code == 404, response.text
    assert response.headers["content-type"] == "application/problem+json"
    assert "999999" in response.json()["detail"]
