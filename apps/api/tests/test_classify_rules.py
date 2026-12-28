"""Reading a household's rules."""

from typing import Any

import pytest
from factories import make_category, make_household
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import ClassificationRule
from spendlens_api.ledger.classify import load_rules

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def make_rule(
    session: AsyncSession, household_id: int, **values: Any
) -> ClassificationRule:
    category = await make_category(session, household_id)
    defaults: dict[str, Any] = {
        "household_id": household_id,
        "priority": 1,
        "conditions": {"description_contains": "made up"},
        "target_category_id": category.id,
        "active": True,
    }
    row = ClassificationRule(**(defaults | values))
    session.add(row)
    await session.flush()
    return row


async def test_rule_lookup_is_household_scoped(session: AsyncSession):
    mine = await make_household(session)
    other = await make_household(session)
    own = await make_rule(session, mine.id)
    await make_rule(session, other.id)

    (found,) = await load_rules(session, mine.id)

    assert (found.id, found.description_contains) == (own.id, "made up")
