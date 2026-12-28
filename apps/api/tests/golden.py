"""Loads the golden dataset of ``fixtures/golden`` into the database."""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from factories import (
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_person,
    make_transaction,
)
from sqlalchemy.ext.asyncio import AsyncSession

GOLDEN = Path(__file__).parent / "fixtures" / "golden"


@dataclass
class GoldenHousehold:
    id: int
    accounts: dict[str, int]


def read_golden(name: str) -> dict[str, Any]:
    return json.loads((GOLDEN / f"{name}.json").read_text("utf-8"))


async def load_golden(
    session: AsyncSession, *, only: int | None = None
) -> list[GoldenHousehold]:
    """Return the dataset's households, in the order the file lists them.

    ``only`` loads that many of them: the API serves a database with one.
    """
    loaded: list[GoldenHousehold] = []
    for spec in read_golden("ledger")["households"][:only]:
        household = await make_household(session, name=spec["name"])
        people = {
            name: await make_person(session, household, display_name=name)
            for name in spec["people"]
        }
        accounts = {
            a["name"]: await make_account(
                session,
                household,
                people[a["owner"]],
                display_name=a["name"],
                account_type=a["type"],
            )
            for a in spec["accounts"]
        }
        categories = {
            name: await make_category(session, household.id, slug=name, name=name)
            for name in spec["categories"]
        }
        merchants = {
            name: await make_merchant(session, household.id, canonical_name=name)
            for name in spec["merchants"]
        }
        for row in spec["transactions"]:
            await make_transaction(
                session,
                accounts[row["account"]],
                posting_date=date.fromisoformat(row["posting_date"]),
                txn_date=date.fromisoformat(row["txn_date"]),
                transaction_type=row["type"],
                amount_minor=row["amount_minor"],
                merchant_id=merchants[row["merchant"]].id if row["merchant"] else None,
                category_id=categories[row["category"]].id if row["category"] else None,
            )
        loaded.append(
            GoldenHousehold(household.id, {k: v.id for k, v in accounts.items()})
        )
    return loaded
