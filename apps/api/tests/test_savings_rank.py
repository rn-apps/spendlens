"""Ranking, counting each saving once, and the status lifecycle."""

import pytest
from factories import make_transaction
from savings_data import make_subscribed
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.analytics.savings import (
    ALLOWED_MOVES,
    InvalidTransition,
    Opportunity,
    check_move,
    counted_total,
    detect_savings,
    rank,
    ranked_opportunities,
    set_status,
)
from spendlens_api.db.models import AuditEvent


def opportunity(row_id, effect, evidence, kind="creep", **overrides):
    values = {
        "type": kind,
        "key": f"k{row_id}",
        "title": f"t{row_id}",
        "evidence_transaction_ids": tuple(evidence),
        "est_annual_effect_minor": effect,
        "assumptions": "One.",
        "uncertainty": "low",
        "id": row_id,
    }
    return Opportunity(**(values | overrides))


def test_rank_orders_by_effect_then_type_then_id():
    ranked = rank(
        [
            opportunity(1, 100, [1], "price_increase"),
            opportunity(3, 100, [2], "unused_subscription"),
            opportunity(2, 100, [3], "unused_subscription"),
            opportunity(4, 500, [4], "price_increase"),
        ]
    )
    assert [o.id for o in ranked] == [4, 2, 3, 1]


def test_overlapping_evidence_counts_only_the_larger_effect():
    ranked = rank([opportunity(1, 100, [1, 2]), opportunity(2, 300, [2, 3])])
    assert [(o.id, o.counted) for o in ranked] == [(2, True), (1, False)]


def test_non_overlapping_opportunities_are_all_counted():
    ranked = rank([opportunity(1, 100, [1]), opportunity(2, 300, [2])])
    assert all(o.counted for o in ranked)


def test_total_is_the_sum_of_counted_effects_only():
    ranked = rank(
        [
            opportunity(1, 100, [1]),
            opportunity(2, 300, [1]),
            opportunity(3, 50, [3]),
            opportunity(4, 900, [4], status="rejected"),
        ]
    )
    assert counted_total(ranked) == 350


def test_price_increase_on_a_counted_subscription_is_not_counted():
    ranked = rank(
        [
            opportunity(1, 600, [1, 2], "price_increase"),
            opportunity(2, 1800, [1, 2], "unused_subscription"),
        ]
    )
    assert [(o.type, o.counted) for o in ranked] == [
        ("unused_subscription", True),
        ("price_increase", False),
    ]


def test_allowed_status_moves_succeed():
    moves = [(old, new) for old, targets in ALLOWED_MOVES.items() for new in targets]
    assert sorted(moves) == [
        ("accepted", "completed"),
        ("accepted", "rejected"),
        ("proposed", "accepted"),
        ("proposed", "rejected"),
        ("rejected", "proposed"),
    ]
    for old, new in moves:
        check_move(old, new)


def test_completed_has_no_further_move():
    for new in ("proposed", "accepted", "rejected", "completed"):
        with pytest.raises(InvalidTransition):
            check_move("completed", new)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_invalid_move_raises_and_leaves_status(session: AsyncSession):
    data = await make_subscribed(session)
    await detect_savings(session, data.filter, {})
    (first, *_), _ = await ranked_opportunities(session, data.household.id)

    with pytest.raises(InvalidTransition):
        await set_status(session, data.household.id, first.id, "completed", None)

    (after, *_), _ = await ranked_opportunities(session, data.household.id)
    assert after.status == "proposed"


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_status_change_writes_audit_event(session: AsyncSession):
    data = await make_subscribed(session)
    await detect_savings(session, data.filter, {})
    (first, *_), _ = await ranked_opportunities(session, data.household.id)

    await set_status(session, data.household.id, first.id, "accepted", "yes")

    (event,) = await session.scalars(
        select(AuditEvent).where(AuditEvent.entity_type == "savings_opportunity")
    )
    assert event.entity_id == first.id
    assert event.before == {"status": "proposed", "status_note": None}
    assert event.after == {"status": "accepted", "status_note": "yes"}
    assert event.reason == "yes"


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_counted_flag_is_recomputed_on_redetect(session: AsyncSession):
    data = await make_subscribed(session)
    await detect_savings(session, data.filter, {})
    found, _ = await ranked_opportunities(session, data.household.id)
    by_type = {o.type: o for o in found}
    assert not by_type["price_increase"].counted

    await set_status(
        session,
        data.household.id,
        by_type["unused_subscription"].id,
        "rejected",
        "keep",
    )
    await make_transaction(
        session, data.account, transaction_type="fee", amount_minor=-300
    )
    await detect_savings(session, data.filter, {})

    found, total = await ranked_opportunities(session, data.household.id)
    by_type = {o.type: o for o in found}
    assert by_type["price_increase"].counted
    assert not by_type["unused_subscription"].counted
    assert total == sum(o.est_annual_effect_minor for o in found if o.counted)
