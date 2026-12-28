"""Classification rules, and the categories and merchants they choose from."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Self

from fastapi import APIRouter, Query
from pydantic import ConfigDict, Field, StringConstraints, model_validator
from rn_forge.web.models import WireModel

from spendlens_api.db.models import ClassificationRule
from spendlens_api.http.dependencies import CurrentHousehold, Id, Session
from spendlens_api.ledger import queries
from spendlens_api.ledger.corrections import (
    RuleChange,
    create_rule,
    delete_rule,
    update_rule,
)

__all__ = ["router"]

router = APIRouter(prefix="/v1")

_Text = Annotated[str, StringConstraints(strip_whitespace=True)]
# What the priority column holds.
_Priority = Annotated[int, Field(ge=0, le=2**31 - 1)]
_Amount = Annotated[int, Field(ge=0, le=2**63 - 1)]


class Conditions(WireModel):
    """What a row must satisfy, all of it. At least one is set."""

    model_config = ConfigDict(extra="forbid")

    merchant_id: Id | None = None
    description_contains: _Text | None = None
    amount_min_minor: _Amount | None = None
    amount_max_minor: _Amount | None = None
    account_id: Id | None = None


class Rule(WireModel):
    """One rule. The lowest priority number applies first.

    ``merchantName`` names the merchant of ``conditions``, if there is one.
    """

    id: int
    name: str | None
    priority: int
    conditions: Conditions
    merchant_name: str | None
    category_id: int
    active: bool


class RuleList(WireModel):
    """Every rule, the first to apply first."""

    items: list[Rule]


class RuleCreate(WireModel):
    """A new rule. Without a priority it comes after the others."""

    name: _Text | None = None
    priority: _Priority | None = None
    category_id: Id
    conditions: Conditions
    active: bool = True


class RulePatch(WireModel):
    """What to change of a rule. ``conditions`` replaces them all."""

    name: _Text | None = None
    priority: _Priority | None = None
    category_id: Id | None = None
    conditions: Conditions | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def _only_the_name_clears(self) -> Self:
        for name in self.model_fields_set - {"name"}:
            if getattr(self, name) is None:
                raise ValueError("only the name of a rule can be null")
        return self


class SavedRule(WireModel):
    """The rule, and how many rows changed category or source."""

    rule: Rule
    changed: int


class DeletedRule(WireModel):
    """How many rows changed category or source."""

    changed: int


class Category(WireModel):
    """One category."""

    id: int
    slug: str
    name: str
    kind: str


class TopCategory(Category):
    """A top-level category with its children."""

    children: list[Category]


class CategoryList(WireModel):
    """The two-level category tree."""

    items: list[TopCategory]


class Merchant(WireModel):
    """One merchant, with its default category."""

    id: int
    name: str
    category_id: int | None


class MerchantList(WireModel):
    """The merchants found."""

    items: list[Merchant]


async def _rules(
    session: Session, household_id: int, rows: Sequence[ClassificationRule]
) -> list[Rule]:
    conditions = [Conditions.model_validate(row.conditions) for row in rows]
    names = await queries.merchant_names(
        session,
        household_id,
        {each.merchant_id for each in conditions if each.merchant_id is not None},
    )
    return [
        Rule(
            id=row.id,
            name=row.name,
            priority=row.priority,
            conditions=each,
            merchant_name=None
            if each.merchant_id is None
            else names.get(each.merchant_id),
            category_id=row.target_category_id,
            active=row.active,
        )
        for row, each in zip(rows, conditions, strict=True)
    ]


def _change(body: RuleCreate | RulePatch) -> RuleChange:
    change = RuleChange()
    given = body.model_fields_set
    if "name" in given:
        change["name"] = body.name or None
    if body.priority is not None:
        change["priority"] = body.priority
    if body.category_id is not None:
        change["category_id"] = body.category_id
    if body.conditions is not None:
        change["conditions"] = body.conditions.model_dump(
            by_alias=False, exclude_none=True
        )
    if body.active is not None:
        change["active"] = body.active
    return change


@router.get("/rules", operation_id="listRules", tags=["rules"])
async def list_rules(household: CurrentHousehold, session: Session) -> RuleList:
    """List the rules."""
    rows = await queries.rules(session, household.id)
    return RuleList(items=await _rules(session, household.id, rows))


@router.post("/rules", operation_id="createRule", tags=["rules"])
async def add_rule(
    body: RuleCreate, household: CurrentHousehold, session: Session
) -> SavedRule:
    """Add a rule and re-classify history."""
    change = _change(body)
    change["active"] = body.active
    row, changed = await create_rule(session, household.id, change)
    (rule,) = await _rules(session, household.id, [row])
    return SavedRule(rule=rule, changed=changed)


@router.patch("/rules/{rule_id}", operation_id="updateRule", tags=["rules"])
async def change_rule(
    rule_id: Id, body: RulePatch, household: CurrentHousehold, session: Session
) -> SavedRule:
    """Change a rule and re-classify history."""
    row, changed = await update_rule(session, household.id, rule_id, _change(body))
    (rule,) = await _rules(session, household.id, [row])
    return SavedRule(rule=rule, changed=changed)


@router.delete("/rules/{rule_id}", operation_id="deleteRule", tags=["rules"])
async def remove_rule(
    rule_id: Id, household: CurrentHousehold, session: Session
) -> DeletedRule:
    """Delete a rule and re-classify history."""
    return DeletedRule(changed=await delete_rule(session, household.id, rule_id))


@router.get("/categories", operation_id="listCategories", tags=["categories"])
async def list_categories(
    household: CurrentHousehold, session: Session
) -> CategoryList:
    """List the categories as a tree."""
    rows = await queries.categories(session, household.id)
    return CategoryList(items=[TopCategory.model_validate(row) for row in rows])


@router.get("/merchants", operation_id="listMerchants", tags=["merchants"])
async def list_merchants(
    household: CurrentHousehold,
    session: Session,
    q: Annotated[str, Query()] = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> MerchantList:
    """Find merchants by name."""
    rows = await queries.merchants(session, household.id, q, limit)
    return MerchantList(items=[Merchant.model_validate(row) for row in rows])
