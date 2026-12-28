"""Correcting a transaction, and what a correction survives."""

from datetime import date

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_statement,
    make_transaction,
)
from sqlalchemy import select

from spendlens_api.db.models import AuditEvent, ReconciliationException
from spendlens_api.ledger.corrections import (
    Correction,
    UnknownTransaction,
    correct_transaction,
)
from spendlens_api.ledger.reconcile import reconcile_household

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


class Seeded:
    pass


@pytest_asyncio.fixture
async def seeded(session):
    seeded = Seeded()
    seeded.household = await make_household(session)
    seeded.account = await make_account(session, seeded.household)
    household_id = seeded.household.id
    seeded.old = await make_category(session, household_id)
    seeded.new = await make_category(session, household_id)
    seeded.merchant = await make_merchant(
        session, household_id, default_category_id=seeded.old.id
    )
    values = {
        "merchant_id": seeded.merchant.id,
        "category_id": seeded.old.id,
        "category_source": "merchant",
    }
    seeded.row = await make_transaction(session, seeded.account, **values)
    seeded.same = await make_transaction(session, seeded.account, **values)
    seeded.manual = await make_transaction(
        session, seeded.account, **values | {"category_source": "manual"}
    )
    await session.commit()
    return seeded


async def _patch(api, row, **body):
    return await api.patch(f"/v1/transactions/{row.id}", json=body)


async def _events(session, row) -> list[AuditEvent]:
    found = await session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "transaction", AuditEvent.entity_id == row.id)
        .order_by(AuditEvent.id)
    )
    return list(found)


async def test_a_category_is_manual_and_audited(api, session, seeded):
    response = await _patch(api, seeded.row, categoryId=seeded.new.id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transaction"]["categoryId"] == seeded.new.id
    assert body["transaction"]["categorySource"] == "manual"
    assert body["reclassified"] == 0
    (event,) = await _events(session, seeded.row)
    assert event.actor == "web"
    assert event.before == {
        "category_id": seeded.old.id,
        "category_source": "merchant",
    }
    assert event.after == {"category_id": seeded.new.id, "category_source": "manual"}


async def test_a_note_is_set_cleared_and_audited(api, session, seeded):
    assert (await _patch(api, seeded.row, note=" for work ")).json()["transaction"][
        "note"
    ] == "for work"
    assert (await _patch(api, seeded.row, note=None)).json()["transaction"][
        "note"
    ] is None

    first, second = await _events(session, seeded.row)
    assert (first.before, first.after) == ({"note": None}, {"note": "for work"})
    assert (second.before, second.after) == ({"note": "for work"}, {"note": None})


async def test_a_type_is_remembered_as_manual_and_audited(api, session, seeded):
    response = await _patch(api, seeded.row, transactionType="adjustment")

    assert response.status_code == 200, response.text
    assert response.json()["transaction"]["transactionType"] == "adjustment"
    # A row that is not spending has no category.
    assert response.json()["transaction"]["categoryId"] is None
    await session.refresh(seeded.row)
    assert seeded.row.details["type_source"] == "manual"
    (event, _) = await _events(session, seeded.row)
    assert event.before == {"transaction_type": "purchase"}
    assert event.after == {"transaction_type": "adjustment", "type_source": "manual"}


async def test_a_type_change_reconciles_the_account(api, session, seeded):
    account = await make_account(session, seeded.household)
    await make_statement(
        session,
        account,
        summary={"purchases": 1000, "closing_balance": 1000},
    )
    row = await make_transaction(
        session, account, transaction_type="fee", posting_date=date(2026, 1, 15)
    )
    await reconcile_household(session, seeded.household.id)
    await session.commit()

    await _patch(api, row, transactionType="purchase")

    statuses = await session.scalars(select(ReconciliationException.status))
    assert set(statuses.all()) == {"cleared"}


async def test_apply_to_merchant_reclassifies_history_but_not_manual_rows(
    api, session, seeded
):
    response = await _patch(
        api, seeded.row, categoryId=seeded.new.id, applyTo="merchant"
    )

    assert response.status_code == 200, response.text
    assert response.json()["reclassified"] == 1
    for row in (seeded.row, seeded.same, seeded.manual):
        await session.refresh(row)
    await session.refresh(seeded.merchant)
    assert seeded.merchant.default_category_id == seeded.new.id
    assert (seeded.same.category_id, seeded.same.category_source) == (
        seeded.new.id,
        "merchant",
    )
    assert (seeded.manual.category_id, seeded.manual.category_source) == (
        seeded.old.id,
        "manual",
    )


@pytest.mark.parametrize(
    "body",
    [
        {"categoryId": 999999},
        {"categoryId": None},
        {"transactionType": None},
        {"transactionType": "gift"},
        {"applyTo": "merchant", "note": "no category"},
    ],
)
async def test_an_impossible_correction_is_refused(api, seeded, body):
    response = await _patch(api, seeded.row, **body)

    assert response.status_code == 422, response.text


async def test_apply_to_merchant_needs_a_merchant(api, session, seeded):
    row = await make_transaction(session, seeded.account)
    await session.commit()

    response = await _patch(api, row, categoryId=seeded.new.id, applyTo="merchant")

    assert response.status_code == 422


async def test_another_households_row_is_not_found(session, seeded):
    other = await make_household(session)
    account = await make_account(session, other)
    row = await make_transaction(session, account)

    with pytest.raises(UnknownTransaction):
        await correct_transaction(
            session, seeded.household.id, row.id, Correction(note="x", set_note=True)
        )


async def test_an_unknown_row_is_not_found(api, seeded):
    response = await api.patch("/v1/transactions/999999", json={"note": "x"})

    assert response.status_code == 404
