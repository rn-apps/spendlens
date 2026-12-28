"""The transaction list, detail and CSV export."""

import csv
import io
from datetime import date
from pathlib import Path

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_category,
    make_household,
    make_import_job,
    make_merchant,
    make_raw_transaction,
    make_source_file,
    make_transaction,
    make_transfer_link,
)
from golden import load_golden, read_golden

from spendlens_api.ledger.audit import record_event

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

CSV = Path(__file__).parent / "fixtures" / "chase" / "card-2026-10.csv"
EXPECTED = read_golden("expected")
PERIOD = dict(read_golden("ledger")["period"])
OUTFLOWS = ["purchase", "fee", "interest", "cash_advance"]


class Seeded:
    pass


@pytest_asyncio.fixture
async def seeded(session):
    seeded = Seeded()
    household = await make_household(session)
    account = await make_account(session, household, display_name="Card")
    category = await make_category(session, household.id, name="Groceries")
    merchant = await make_merchant(session, household.id, canonical_name="MART")
    seeded.household, seeded.account = household, account
    seeded.category, seeded.merchant = category, merchant
    seeded.first = await make_transaction(
        session,
        account,
        txn_date=date(2026, 1, 1),
        amount_minor=-3000,
        description="MART 100% ORGANIC",
        merchant_id=merchant.id,
        category_id=category.id,
        category_source="manual",
    )
    seeded.second = await make_transaction(
        session,
        account,
        txn_date=date(2026, 1, 2),
        amount_minor=-9000,
        description="=HYPERLINK(1)",
        note="@home",
    )
    seeded.third = await make_transaction(
        session,
        account,
        txn_date=date(2026, 1, 3),
        amount_minor=500,
        transaction_type="refund",
        status="review",
        description="+REFUND",
    )
    await session.commit()
    return seeded


async def _list(api, **params):
    response = await api.get("/v1/transactions", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _ids(body) -> list[int]:
    return [row["id"] for row in body["items"]]


async def test_rows_carry_account_merchant_category_and_source(api, seeded):
    body = await _list(api)

    assert _ids(body) == [seeded.third.id, seeded.second.id, seeded.first.id]
    assert (body["totalCount"], body["sumMinor"], body["currency"]) == (
        3,
        -11500,
        "USD",
    )
    row = body["items"][-1]
    assert (row["accountId"], row["accountName"]) == (seeded.account.id, "Card")
    assert (row["merchantId"], row["merchantName"]) == (seeded.merchant.id, "MART")
    assert (row["categoryId"], row["categoryName"], row["categorySource"]) == (
        seeded.category.id,
        "Groceries",
        "manual",
    )
    assert (row["date"], row["amountMinor"]) == ("2026-01-01", -3000)


@pytest.mark.parametrize(
    ("params", "wanted"),
    [
        ({"q": "organic"}, ["first"]),
        ({"q": "100%"}, ["first"]),
        ({"q": "mart"}, ["first"]),
        ({"q": "home"}, ["second"]),
        ({"type": "refund"}, ["third"]),
        ({"type": ["refund", "purchase"]}, ["third", "second", "first"]),
        ({"status": "review"}, ["third"]),
        ({"uncategorized": "true"}, ["third", "second"]),
        ({"sort": "amount"}, ["second", "first", "third"]),
        ({"from": "2026-01-02", "to": "2026-01-02"}, ["second"]),
    ],
)
async def test_the_list_filters_and_sorts(api, seeded, params, wanted):
    body = await _list(api, **params)

    assert _ids(body) == [getattr(seeded, name).id for name in wanted]
    assert body["totalCount"] == len(wanted)


async def test_ids_select_rows(api, seeded):
    body = await _list(api, ids=[seeded.first.id, seeded.third.id])

    assert _ids(body) == [seeded.third.id, seeded.first.id]


@pytest.mark.parametrize("sort", ["date", "amount"])
async def test_pages_follow_one_another_and_keep_the_totals(api, seeded, sort):
    seen: list[int] = []
    token = None
    for _ in range(3):
        params = {"pageSize": 1, "sort": sort}
        body = await _list(api, **params | ({"pageToken": token} if token else {}))
        assert (body["totalCount"], body["sumMinor"]) == (3, -11500)
        seen += _ids(body)
        token = body["nextPageToken"]

    assert token is None
    assert sorted(seen) == sorted([seeded.first.id, seeded.second.id, seeded.third.id])


async def test_detail_shows_provenance_masked_transfer_and_history(
    api, session, seeded
):
    household_id = seeded.household.id
    source = await make_source_file(
        session, household_id, original_filename="january.csv"
    )
    job = await make_import_job(session, seeded.account, source_file_id=source.id)
    await make_raw_transaction(
        session,
        job,
        transaction_id=seeded.first.id,
        row_ref="7",
        columns={
            "Description": "PAYMENT TO 000000001234 ON 2026-01-01",
            "Card": "4111 1111 1111 1111",
            "Amount": "-30.00",
        },
    )
    checking = await make_account(session, seeded.household, account_type="checking")
    other = await make_transaction(session, checking, amount_minor=3000)
    await make_transfer_link(session, seeded.first, other)
    record_event(
        session,
        household_id,
        actor="user",
        entity_type="transaction",
        entity_id=seeded.first.id,
        before={"category_id": None},
        after={"category_id": seeded.category.id},
        reason="checked",
    )
    await session.commit()

    body = (await api.get(f"/v1/transactions/{seeded.first.id}")).json()

    assert body["currency"] == "USD"
    assert body["transaction"]["id"] == seeded.first.id
    (provenance,) = body["provenance"]
    assert (provenance["fileName"], provenance["importJobId"]) == (
        "january.csv",
        job.id,
    )
    assert (provenance["rowRef"], provenance["sourceFormat"]) == ("7", "csv")
    assert provenance["columns"] == {
        "Description": "PAYMENT TO ****1234 ON 2026-01-01",
        "Card": "****1111",
        "Amount": "-30.00",
    }
    assert body["transfer"]["transaction"]["id"] == other.id
    assert body["transfer"]["matchMethod"] == "manual"
    (event,) = body["history"]
    assert (event["actor"], event["reason"]) == ("user", "checked")
    assert event["after"] == {"category_id": seeded.category.id}


async def test_an_unknown_transaction_is_not_found(api, seeded):
    response = await api.get("/v1/transactions/999999")

    assert response.status_code == 404


async def _export(api, **params) -> list[dict[str, str]]:
    response = await api.get("/v1/transactions/export.csv", params=params)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    return list(csv.DictReader(io.StringIO(response.text)))


async def test_export_escapes_text_cells_that_a_spreadsheet_would_run(api, seeded):
    rows = await _export(api)

    assert [row["Description"] for row in rows] == [
        "'+REFUND",
        "'=HYPERLINK(1)",
        "MART 100% ORGANIC",
    ]
    assert rows[1]["Note"] == "'@home"
    assert [row["Amount"] for row in rows] == ["5.00", "-90.00", "-30.00"]


async def test_export_sum_matches_the_analytics_total(api, session):
    await load_golden(session, only=1)
    await session.commit()

    rows = await _export(api, **PERIOD, type=OUTFLOWS)
    summary = (await api.get("/v1/analytics/summary", params=PERIOD)).json()
    listed = await _list(api, **PERIOD, type=OUTFLOWS, pageSize=200)

    exported = sum(int(row["Amount"].replace(".", "")) for row in rows)
    gross = EXPECTED["period_totals"]["gross"]
    assert summary["current"]["grossSpendMinor"] == gross
    assert exported == listed["sumMinor"] == -gross
    assert len(rows) == listed["totalCount"]


async def test_uploaded_rows_have_their_columns_as_provenance(api, session):
    household = await make_household(session)
    account = await make_account(session, household, institution="chase", last4="1234")
    await session.commit()
    await api.post(
        "/v1/imports",
        data={"accountId": str(account.id)},
        files={"file": ("card.csv", CSV.read_bytes())},
    )
    row = (await _list(api, pageSize=1))["items"][0]

    body = (await api.get(f"/v1/transactions/{row['id']}")).json()

    (provenance,) = body["provenance"]
    assert provenance["fileName"] == "card.csv"
    assert "Description" in provenance["columns"]
