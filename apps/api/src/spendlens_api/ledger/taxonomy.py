"""The seeded category taxonomy, and loading it into a household."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

from rn_forge.commons.fs.documents import YamlUtils
from rn_forge.sqlalchemy import upsert
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import Category
from spendlens_api.db.repository import HouseholdRepository

__all__ = ["CategorySpec", "load_taxonomy", "read_taxonomy"]


@dataclass(frozen=True)
class CategorySpec:
    """One category of the seeded taxonomy, with its kind resolved."""

    slug: str
    name: str
    kind: str
    parent_slug: str | None


def read_taxonomy() -> Sequence[CategorySpec]:
    """Return the packaged categories, every parent before its children."""
    text = (files("spendlens_api") / "data" / "taxonomy.yaml").read_text("utf-8")
    tops: list[dict[str, Any]] = YamlUtils.load(text, root_key="categories")
    entries: list[CategorySpec] = []
    for top in tops:
        entries.append(CategorySpec(top["slug"], top["name"], top["kind"], None))
        entries.extend(
            CategorySpec(
                child["slug"],
                child["name"],
                child.get("kind", top["kind"]),
                top["slug"],
            )
            for child in top.get("children", [])
        )
    return entries


async def load_taxonomy(session: AsyncSession, household_id: int) -> None:
    """Add the categories the household lacks, leaving existing rows unchanged.

    Categories are matched on their slug. The caller's transaction commits.
    """
    repository = HouseholdRepository(session, household_id)
    entries = read_taxonomy()
    # Parents first: a child needs the id of its parent.
    for is_child in (False, True):
        ids = {row.slug: row.id for row in await repository.list(Category)}
        missing = [
            {
                "household_id": household_id,
                "slug": entry.slug,
                "name": entry.name,
                "kind": entry.kind,
                "parent_id": ids[entry.parent_slug] if entry.parent_slug else None,
            }
            for entry in entries
            if (entry.parent_slug is not None) is is_child and entry.slug not in ids
        ]
        await upsert(
            session,
            Category,
            missing,
            key=("household_id", "slug"),
            fields=("name", "kind", "parent_id"),
            actor="taxonomy-load",
        )
