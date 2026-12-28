"""Who the API answers: this machine only, and only once a household exists."""

import pytest
from factories import make_household
from rn_forge.web import PROBLEM_MEDIA_TYPE

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def test_no_household_is_a_conflict_that_says_what_to_run(api):
    response = await api.get("/v1/accounts")

    assert response.status_code == 409
    assert response.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)
    assert "spendlens household init" in response.json()["detail"]


@pytest.mark.parametrize(
    "host", ["localhost", "localhost:4200", "127.0.0.1:8000", "[::1]:8000", "[::1]"]
)
async def test_local_hosts_are_served(api, host):
    response = await api.get("/livez", headers={"Host": host})

    assert response.status_code == 200


@pytest.mark.parametrize(
    "host",
    ["example.com", "localhost.example.com", "example.com@localhost", "10.0.0.1:8000"],
)
async def test_other_hosts_are_refused(api, host):
    response = await api.get("/v1/accounts", headers={"Host": host})

    assert response.status_code == 400
    assert response.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)


@pytest.mark.parametrize(
    "origin", ["http://example.com", "null", "http://localhost.example.com"]
)
async def test_a_change_from_another_origin_is_refused(api, session, origin):
    await make_household(session)
    await session.commit()

    response = await api.post("/v1/imports", headers={"Origin": origin})

    assert response.status_code == 403
    assert response.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)


async def test_a_local_origin_may_change_state_and_no_cors_header_is_sent(api, session):
    await make_household(session)
    await session.commit()

    response = await api.post(
        "/v1/imports", headers={"Origin": "http://localhost:4200"}
    )

    assert response.status_code == 422
    assert not any(
        name.startswith("access-control-allow-") for name in response.headers
    )
