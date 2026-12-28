"""The review queue, and the actions that empty it."""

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
    make_statement,
    make_transaction,
)
from sqlalchemy import func, select

from spendlens_api.db.models import (
    AuditEvent,
    RawTransaction,
    ReconciliationException,
    Transaction,
)
from spendlens_api.ledger.queries import review_queue
from spendlens_api.ledger.reconcile import reconcile_household

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

CSV = Path(__file__).parent / "fixtures" / "chase" / "card-2026-10.csv"
KINDS = [
    "unclassified",
    "ambiguous_transfer",
    "unmatched_card_payment",
    "import_collision",
    "reconciliation_exception",
]


class Seeded:
    pass


@pytest_asyncio.fixture
async def seeded(session):
    """One item of every kind."""
    seeded = Seeded()
    seeded.household = await make_household(session)
    checking = await make_account(
        session, seeded.household, account_type="checking", display_name="Checking"
    )
    card = await make_account(session, seeded.household, display_name="Card")
    seeded.card = card
    seeded.category = await make_category(session, seeded.household.id)
    merchant = await make_merchant(
        session, seeded.household.id, canonical_name="Corner Shop"
    )
    seeded.merchant = merchant
    seeded.shopping = [
        await make_transaction(
            session,
            card,
            merchant_id=merchant.id,
            txn_date=date(2026, 1, day),
            amount_minor=-100,
        )
        for day in range(1, 8)
    ]
    # Two debits could each have paid the one credit.
    seeded.ambiguous = [
        await make_transaction(
            session,
            account,
            amount_minor=amount,
            transaction_type=kind,
            txn_date=date(2026, 3, 1),
        )
        for account, amount, kind in (
            (checking, -5000, "other"),
            (checking, -5000, "other"),
            (card, 5000, "card_payment"),
        )
    ]
    await make_statement(
        session,
        checking,
        period_start=date(2026, 5, 1),
        period_end=date(2026, 5, 31),
    )
    seeded.unmatched = await make_transaction(
        session,
        card,
        amount_minor=7000,
        transaction_type="card_payment",
        txn_date=date(2026, 5, 10),
    )
    seeded.held = await make_transaction(
        session,
        card,
        status="review",
        txn_date=date(2026, 6, 1),
        category_id=seeded.category.id,
        category_source="manual",
    )
    statement = await make_statement(session, card)
    seeded.exception = ReconciliationException(
        household_id=seeded.household.id,
        statement_id=statement.id,
        term="purchases",
        expected_minor=900,
        actual_minor=700,
        currency="USD",
        status="open",
    )
    session.add(seeded.exception)
    await session.commit()
    return seeded


async def _review(api, **params):
    response = await api.get("/v1/review", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _of(body, kind):
    return [item for item in body["items"] if item["kind"] == kind]


def _ids(item) -> list[int]:
    return [row["id"] for row in item["transactions"]]


async def test_every_kind_is_listed_with_counts_and_its_rows(api, seeded):
    body = await _review(api)

    assert body["counts"] == dict.fromkeys(KINDS, 1)
    assert body["currency"] == "USD"
    assert sorted(item["kind"] for item in body["items"]) == sorted(KINDS)
    assert len({item["key"] for item in body["items"]}) == len(KINDS)
    (group,) = _of(body, "unclassified")
    assert (group["merchantId"], group["merchantName"]) == (
        seeded.merchant.id,
        "Corner Shop",
    )
    assert (group["rowCount"], group["totalMinor"]) == (7, -700)
    assert _ids(group) == [row.id for row in reversed(seeded.shopping)][:5]
    (ambiguous,) = _of(body, "ambiguous_transfer")
    assert _ids(ambiguous) == [row.id for row in seeded.ambiguous]
    (unmatched,) = _of(body, "unmatched_card_payment")
    assert _ids(unmatched) == [seeded.unmatched.id]
    (held,) = _of(body, "import_collision")
    assert _ids(held) == [seeded.held.id]
    (mismatch,) = _of(body, "reconciliation_exception")
    assert mismatch["exception"]["id"] == seeded.exception.id
    assert mismatch["exception"]["accountName"] == "Card"
    assert (
        mismatch["exception"]["expectedMinor"],
        mismatch["exception"]["actualMinor"],
    ) == (900, 700)


@pytest.mark.parametrize("kind", KINDS)
async def test_kind_filters_the_items_and_keeps_every_count(api, seeded, kind):
    body = await _review(api, kind=kind)

    assert [item["kind"] for item in body["items"]] == [kind]
    assert body["counts"] == dict.fromkeys(KINDS, 1)


async def test_limit_caps_each_kind_but_not_the_counts(api, session, seeded):
    await make_transaction(session, seeded.card, amount_minor=-9999)
    await session.commit()

    body = await _review(api, limit=1)

    assert body["counts"]["unclassified"] == 2
    (group,) = _of(body, "unclassified")
    assert (group["merchantId"], group["totalMinor"]) == (None, -9999)
    assert (await api.get("/v1/review", params={"limit": 201})).status_code == 422


async def test_a_resolved_exception_is_gone(api, session, seeded):
    url = f"/v1/exceptions/{seeded.exception.id}/resolve"

    response = await api.post(url, json={"note": " a bank error "})

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "resolved"
    assert response.json()["resolutionNote"] == "a bank error"
    assert _of(await _review(api), "reconciliation_exception") == []
    again = await api.post(url, json={"note": "twice"})
    assert again.status_code == 409
    missing = await api.post("/v1/exceptions/999999/resolve", json={"note": "x"})
    assert missing.status_code == 404


@pytest.mark.parametrize("note", ["", "   "])
async def test_a_blank_note_is_refused(api, seeded, note):
    response = await api.post(
        f"/v1/exceptions/{seeded.exception.id}/resolve", json={"note": note}
    )

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_accept_posts_a_held_row(api, session, seeded):
    response = await api.post(f"/v1/transactions/{seeded.held.id}/accept")

    assert response.status_code == 200, response.text
    assert response.json()["status"] != "review"
    assert _of(await _review(api), "import_collision") == []
    event = await session.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == seeded.held.id,
            AuditEvent.entity_type == "transaction",
            AuditEvent.actor == "web",
        )
    )
    assert (event.before, event.after) == ({"status": "review"}, {"status": "posted"})


async def test_accept_reconciles_the_account(api, session, seeded):
    account = await make_account(session, seeded.household)
    await make_statement(
        session, account, summary={"purchases": 2000, "closing_balance": 2000}
    )
    row = await make_transaction(
        session, account, status="review", posting_date=date(2026, 1, 15)
    )
    # One row is in: without it the statement would only be awaiting rows.
    await make_transaction(session, account, posting_date=date(2026, 1, 16))
    await reconcile_household(session, seeded.household.id)
    await session.commit()

    response = await api.post(f"/v1/transactions/{row.id}/accept")

    assert response.json()["status"] == "posted"
    statuses = await session.scalars(
        select(ReconciliationException.status).where(
            ReconciliationException.id != seeded.exception.id
        )
    )
    assert set(statuses.all()) == {"cleared"}


async def test_discard_removes_a_held_row_and_keeps_its_raw_row(api, session, seeded):
    job = await make_import_job(session, seeded.card)
    raw = await make_raw_transaction(session, job, transaction_id=seeded.held.id)
    await session.commit()
    held_id = seeded.held.id

    response = await api.post(f"/v1/transactions/{held_id}/discard")

    assert response.status_code == 204, response.text
    assert (await api.get(f"/v1/transactions/{held_id}")).status_code == 404
    assert _of(await _review(api), "import_collision") == []
    await session.refresh(raw)
    assert raw.transaction_id is None
    event = await session.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == held_id, AuditEvent.entity_type == "transaction"
        )
    )
    assert (event.actor, event.after) == ("web", None)
    assert event.before["id"] == held_id
    assert (event.before["amount_minor"], event.before["status"]) == (-1000, "review")
    assert event.before["txn_date"] == "2026-06-01"
    assert event.before["description"] == "EXAMPLE STORE"


async def test_a_reimport_does_not_bring_a_discarded_row_back(api, session):
    household = await make_household(session)
    account = await make_account(session, household, institution="chase", last4="1234")
    await session.commit()
    header, *lines = CSV.read_text().splitlines()

    async def upload(rows):
        data = "\n".join([header, *rows]) + "\n"
        return await api.post(
            "/v1/imports",
            data={"accountId": str(account.id)},
            files={"file": ("card.csv", data.encode())},
        )

    await upload(lines)
    row = await session.scalar(select(Transaction).limit(1))
    row.status = "review"
    await session.commit()
    before = await session.scalar(select(func.count()).select_from(Transaction))
    await api.post(f"/v1/transactions/{row.id}/discard")

    again = (await upload(lines[::-1])).json()

    assert (again["outcome"], again["rowsNew"]) == ("imported", 0)
    session.expire_all()
    after = await session.scalar(select(func.count()).select_from(Transaction))
    assert after == before - 1
    raws = await session.scalar(
        select(func.count())
        .select_from(RawTransaction)
        .where(RawTransaction.transaction_id.is_(None))
    )
    assert raws == 1


@pytest.mark.parametrize("action", ["accept", "discard"])
async def test_only_a_held_row_is_accepted_or_discarded(api, seeded, action):
    response = await api.post(f"/v1/transactions/{seeded.unmatched.id}/{action}")

    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert (await api.post(f"/v1/transactions/999999/{action}")).status_code == 404


async def test_a_category_resolves_an_unclassified_group(api, session, seeded):
    await api.patch(
        f"/v1/transactions/{seeded.shopping[0].id}",
        json={"categoryId": seeded.category.id, "applyTo": "merchant"},
    )

    assert _of(await _review(api), "unclassified") == []


async def test_another_households_rows_are_not_listed(session, seeded):
    other = await make_household(session)

    queue = await review_queue(session, other.id, None, 50)

    assert queue.items == []
    assert queue.counts == dict.fromkeys(KINDS, 0)
