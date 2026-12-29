"""The tags a household puts on transactions."""

from __future__ import annotations

from fastapi import APIRouter, Response
from rn_forge.web.models import WireModel

from spendlens_api.http.dependencies import CurrentHousehold, Id, Session
from spendlens_api.ledger import queries
from spendlens_api.ledger.corrections import create_tag, delete_tag, rename_tag

__all__ = ["router"]

router = APIRouter(prefix="/v1/tags", tags=["tags"])


class Tag(WireModel):
    """One tag. The count covers transactions of every status."""

    id: int
    name: str
    slug: str
    transaction_count: int


class TagList(WireModel):
    """Every tag, by name."""

    items: list[Tag]


class TagName(WireModel):
    """The name of a tag."""

    name: str


async def _saved(session: Session, household_id: int, tag_id: int) -> Tag:
    (row,) = await queries.tags(session, household_id, tag_id)
    return Tag.model_validate(row)


@router.get("", operation_id="listTags")
async def list_tags(household: CurrentHousehold, session: Session) -> TagList:
    """List the tags."""
    rows = await queries.tags(session, household.id)
    return TagList(items=[Tag.model_validate(row) for row in rows])


@router.post("", operation_id="createTag")
async def add_tag(body: TagName, household: CurrentHousehold, session: Session) -> Tag:
    """Add a tag."""
    tag = await create_tag(session, household.id, body.name)
    return await _saved(session, household.id, tag.id)


@router.patch("/{tag_id}", operation_id="updateTag")
async def change_tag(
    tag_id: Id, body: TagName, household: CurrentHousehold, session: Session
) -> Tag:
    """Rename a tag."""
    await rename_tag(session, household.id, tag_id, body.name)
    return await _saved(session, household.id, tag_id)


@router.delete(
    "/{tag_id}",
    operation_id="deleteTag",
    status_code=204,
    response_class=Response,
)
async def remove_tag(tag_id: Id, household: CurrentHousehold, session: Session) -> None:
    """Delete a tag and take it off every transaction."""
    await delete_tag(session, household.id, tag_id)
