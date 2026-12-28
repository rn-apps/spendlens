"""Upload, import history, accounts and people."""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
import pytest_asyncio
from factories import make_account, make_household, make_person
from sqlalchemy import func, select

from spendlens_api.db.models import (
    ImportJob,
    RawTransaction,
    SourceFile,
    Transaction,
)

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

CSV = Path(__file__).parent / "fixtures" / "chase" / "card-2026-10.csv"
MEGABYTE = 1024 * 1024


@pytest_asyncio.fixture
async def account(session):
    household = await make_household(session)
    owner = await make_person(session, household, display_name="Owner")
    await make_person(session, household, display_name="Shop", kind="external")
    account = await make_account(
        session,
        household,
        owner,
        institution="chase",
        last4="1234",
        display_name="Card",
    )
    await session.commit()
    return account


async def _upload(api, account_id, data=None, name="card.csv"):
    return await api.post(
        "/v1/imports",
        data={"accountId": str(account_id)},
        files={"file": (name, data if data is not None else CSV.read_bytes())},
    )


async def _rows(session) -> list[int]:
    found = [
        await session.scalar(select(func.count()).select_from(model))
        for model in (SourceFile, ImportJob, RawTransaction, Transaction)
    ]
    await session.commit()
    return found


async def test_upload_imports_processes_and_returns_every_count(api, session, account):
    response = await _upload(api, account.id)

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "imported"
    assert body["importJobId"] is not None
    assert [body[name] for name in ("rowsRead", "rowsNew")] == [9, 9]
    assert [
        body[name]
        for name in ("rowsMatched", "rowsDuplicate", "rowsSkipped", "rowsReview")
    ] == [0, 0, 0, 0]
    processing = body["processing"]
    assert processing["linkedTransfers"] == 0
    assert processing["openExceptions"] == 0
    assert processing["classified"]["changed"] >= 0
    assert processing["classified"]["unclassified"] > 0
    merchants = await session.scalars(select(Transaction.merchant_id))
    assert all(merchants.all())

    again = await _upload(api, account.id)

    assert again.status_code == 200
    assert again.json()["outcome"] == "already_imported"
    assert await _rows(session) == [1, 1, 9, 9]


async def test_a_file_over_twenty_megabytes_is_too_large(api, session, account):
    for size in (20 * MEGABYTE + 1, 22 * MEGABYTE):
        response = await _upload(api, account.id, b"x" * size)

        assert response.status_code == 413
    assert await _rows(session) == [0, 0, 0, 0]


async def test_an_unknown_account_is_not_found(api, session, account):
    response = await _upload(api, account.id + 100)

    assert response.status_code == 404
    assert await _rows(session) == [0, 0, 0, 0]


async def test_a_format_with_no_parser_is_refused(api, session, account):
    response = await _upload(api, account.id, b"OFX", "card.ofx")

    assert response.status_code == 422
    assert "chase-credit_card-csv" in response.json()["detail"]
    assert await _rows(session) == [0, 0, 0, 0]


async def test_imports_are_listed_newest_first_with_keyset_paging(api, account):
    lines = CSV.read_bytes().splitlines(keepends=True)
    for number in (1, 2, 3):
        response = await _upload(
            api, account.id, lines[0] + lines[number], f"{number}.csv"
        )
        assert response.status_code == 200

    first = (await api.get("/v1/imports", params={"pageSize": 2})).json()
    second = (
        await api.get(
            "/v1/imports",
            params={"pageSize": 2, "pageToken": first["nextPageToken"]},
        )
    ).json()

    assert [job["fileName"] for job in first["items"]] == ["3.csv", "2.csv"]
    assert [job["fileName"] for job in second["items"]] == ["1.csv"]
    assert second["nextPageToken"] is None
    job = first["items"][0]
    assert (job["accountId"], job["accountName"]) == (account.id, "Card")
    assert (job["sourceFormat"], job["status"]) == ("csv", "succeeded")
    assert (job["rowsRead"], job["rowsNew"], job["rowsMatched"]) == (1, 1, 0)


async def test_page_size_is_clamped_and_a_bad_token_is_refused(api, account):
    assert (await api.get("/v1/imports", params={"pageSize": 1000})).status_code == 200
    response = await api.get("/v1/imports", params={"pageToken": "nonsense"})

    assert response.status_code == 400


async def test_accounts_list_owner_statements_and_last_import(api, account):
    before = (await api.get("/v1/accounts")).json()["items"]
    await _upload(api, account.id)

    (after,) = (await api.get("/v1/accounts")).json()["items"]

    assert (before[0]["statementCount"], before[0]["lastImportedOn"]) == (0, None)
    assert (after["id"], after["name"], after["last4"]) == (account.id, "Card", "1234")
    assert (after["owner"], after["ownerPersonId"]) == (
        "Owner",
        account.owner_person_id,
    )
    assert after["statementCount"] == 0
    assert date.fromisoformat(after["lastImportedOn"]) == datetime.now(UTC).date()


async def test_people_lists_members_only(api, account):
    response = await api.get("/v1/people")

    assert response.json() == {
        "items": [{"id": account.owner_person_id, "name": "Owner"}]
    }
