"""The seeded category taxonomy and the command that loads it."""

import asyncio
from collections import Counter
from importlib.resources import files
from typing import Any

import pytest
from factories import make_household
from rn_forge.commons.fs.documents import YamlUtils
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.cli import main
from spendlens_api.db.models import Category
from spendlens_api.ledger.taxonomy import read_taxonomy

_REQUIRED = [
    "food/groceries",
    "food/restaurants",
    "food/fast-food",
    "food/coffee",
    "travel/flights",
    "travel/hotels",
    "travel/other-travel",
    "transport/fuel",
    "transport/parking-tolls",
    "transport/public-transit",
    "transport/rideshare",
    "transport/car-maintenance",
    "utilities/electricity",
    "utilities/gas",
    "utilities/water",
    "utilities/internet",
    "utilities/phone",
    "utilities/other-utilities",
    "shopping/general",
    "shopping/clothing",
    "shopping/electronics",
    "health/medical",
    "health/pharmacy",
    "home/furnishings",
    "home/maintenance",
    "housing/rent",
    "housing/mortgage",
    "housing/hoa",
    "insurance/car-insurance",
    "fees/bank-fees",
    "fees/interest",
    "fees/annual-fees",
    "entertainment/events",
    "entertainment/streaming",
    "gifts/donations",
    "gifts/gifts-given",
    "services/professional",
    "personal/personal-care",
    "personal/fitness",
    "education/courses",
    "income/salary",
    "income/interest-income",
    "income/other-income",
]


def _raw() -> list[dict[str, Any]]:
    text = (files("spendlens_api") / "data" / "taxonomy.yaml").read_text("utf-8")
    return YamlUtils.load(text, root_key="categories")


async def _categories(session: AsyncSession) -> dict[str, Category]:
    rows = await session.scalars(
        select(Category).execution_options(populate_existing=True)
    )
    return {row.slug: row for row in rows}


async def _load() -> int:
    return await asyncio.to_thread(main, ["taxonomy", "load"])


def test_taxonomy_file_has_two_levels_only() -> None:
    for top in _raw():
        for child in top.get("children", []):
            assert "children" not in child, child["slug"]


def test_taxonomy_counts_are_in_range() -> None:
    tops = _raw()

    assert 12 <= len(tops) <= 18
    assert 50 <= sum(len(top.get("children", [])) for top in tops) <= 70


def test_taxonomy_every_entry_has_valid_kind() -> None:
    assert {entry.kind for entry in read_taxonomy()} == {
        "essential",
        "discretionary",
    }


def test_taxonomy_names_unique_within_parent() -> None:
    names = Counter(
        (entry.parent_slug, entry.name.casefold()) for entry in read_taxonomy()
    )

    assert [key for key, count in names.items() if count > 1] == []


def test_taxonomy_slugs_are_unique_and_follow_the_parent() -> None:
    entries = read_taxonomy()

    assert len({entry.slug for entry in entries}) == len(entries)
    for entry in entries:
        *parent, leaf = entry.slug.split("/")
        assert parent == ([entry.parent_slug] if entry.parent_slug else [])
        assert leaf


def test_taxonomy_holds_the_required_categories() -> None:
    assert set(_REQUIRED) <= {entry.slug for entry in read_taxonomy()}


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_taxonomy_load_inserts_categories(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    await make_household(session)
    await session.commit()

    assert await _load() == 0

    rows = await _categories(session)
    entries = read_taxonomy()
    assert set(rows) == {entry.slug for entry in entries}
    for entry in entries:
        row = rows[entry.slug]
        parent = rows[entry.parent_slug].id if entry.parent_slug else None
        assert (row.name, row.kind, row.parent_id) == (entry.name, entry.kind, parent)
        assert row.created_by == "taxonomy-load"


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_taxonomy_load_twice_is_idempotent(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    await make_household(session)
    await session.commit()
    assert await _load() == 0
    first = {slug: row.id for slug, row in (await _categories(session)).items()}

    assert await _load() == 0

    assert {slug: row.id for slug, row in (await _categories(session)).items()} == first


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_taxonomy_load_keeps_edited_category(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    await make_household(session)
    await session.commit()
    assert await _load() == 0
    await session.execute(
        update(Category)
        .where(Category.slug == "food")
        .values(name="Eating", kind="discretionary", archived=True)
    )
    await session.execute(delete(Category).where(Category.slug == "food/coffee"))
    await session.commit()

    assert await _load() == 0

    rows = await _categories(session)
    food = rows["food"]
    assert (food.name, food.kind, food.archived) == ("Eating", "discretionary", True)
    assert rows["food/coffee"].parent_id == food.id


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_taxonomy_load_without_household_says_to_init(
    cli_database: PostgresSchema, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await _load() == 1

    assert "run spendlens household init first" in capsys.readouterr().err
