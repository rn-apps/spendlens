"""The changes a person makes to the ledger.

Each one is audited, then whatever it can affect is recomputed. A category set
by hand is manual, and a type set by hand is remembered, so no later run
replaces either. The caller's transaction commits every function here.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, TypedDict

from rn_forge.commons.exceptions import AppException
from sqlalchemy import ColumnElement, delete, func, inspect, select, union, update
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    AllocationTag,
    Category,
    ClassificationRule,
    ClassificationSuggestion,
    Merchant,
    Person,
    RawTransaction,
    Tag,
    Transaction,
    TransactionAllocation,
    TransactionTag,
)
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.audit import record_event
from spendlens_api.ledger.classify import CLASSIFIABLE_TYPES, classify_household
from spendlens_api.ledger.reconcile import reconcile_account
from spendlens_api.money import from_minor

__all__ = [
    "Correction",
    "InvalidCorrection",
    "NotInReview",
    "Part",
    "RuleChange",
    "UnknownRule",
    "UnknownTag",
    "UnknownTransaction",
    "accept_transaction",
    "correct_transaction",
    "create_rule",
    "create_tag",
    "delete_rule",
    "delete_tag",
    "discard_transaction",
    "rename_tag",
    "split_transaction",
    "update_rule",
]

_ACTOR = "web"


class UnknownTransaction(AppException):
    """The household has no transaction with the id."""


class UnknownRule(AppException):
    """The household has no rule with the id."""


class UnknownTag(AppException):
    """The household has no tag with the id."""


class NotInReview(AppException):
    """Only a row held for review can be accepted or discarded."""


class InvalidCorrection(AppException):
    """The change refers to something that is not there, or cannot apply."""


@dataclass(frozen=True)
class Correction:
    """What to change of one transaction. ``None`` leaves a value as it is.

    The note alone can be cleared, so it changes only when ``set_note`` is true.
    ``apply_to_merchant`` also makes the category the merchant's default.
    ``tag_ids`` replaces the row's tags; an empty set removes them all.
    """

    category_id: int | None = None
    transaction_type: str | None = None
    note: str | None = None
    set_note: bool = False
    apply_to_merchant: bool = False
    tag_ids: frozenset[int] | None = None


@dataclass(frozen=True)
class Part:
    """One part of a split. Without a person it is for the account's owner."""

    amount_minor: int
    category_id: int
    person_id: int | None
    memo: str | None
    tag_ids: frozenset[int] = frozenset()


class RuleChange(TypedDict, total=False):
    """The values of a rule to set. ``conditions`` replaces them all."""

    name: str | None
    priority: int
    category_id: int
    conditions: Mapping[str, int | str | None]
    active: bool


def _audit(
    session: AsyncSession,
    household_id: int,
    entity_type: str,
    entity_id: int,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    record_event(
        session,
        household_id,
        actor=_ACTOR,
        entity_type=entity_type,
        entity_id=entity_id,
        before=before,
        after=after,
        reason=None,
    )


async def _transaction(
    session: AsyncSession, household_id: int, transaction_id: int, lock: bool = False
) -> Transaction:
    """The household's transaction, locked until the commit if *lock* is true."""
    statement = select(Transaction).where(
        Transaction.household_id == household_id, Transaction.id == transaction_id
    )
    if lock:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    row = await session.scalar(statement)
    if row is None:
        raise UnknownTransaction("no transaction has id {}", transaction_id)
    return row


async def _check_category(
    session: AsyncSession, household_id: int, category_id: int
) -> None:
    repository = HouseholdRepository(session, household_id)
    if await repository.get(Category, category_id) is None:
        raise InvalidCorrection("no category has id {}", category_id)


async def _tags(
    session: AsyncSession, household_id: int, *conditions: ColumnElement[bool]
) -> list[Tag]:
    """The household's tags that meet *conditions*, by name."""
    found = await session.scalars(
        select(Tag)
        .where(Tag.household_id == household_id, *conditions)
        .order_by(func.lower(Tag.name), Tag.id)
    )
    return list(found)


async def _tags_of(
    session: AsyncSession, household_id: int, transaction_id: int
) -> list[Tag]:
    linked = select(TransactionTag.tag_id).where(
        TransactionTag.household_id == household_id,
        TransactionTag.transaction_id == transaction_id,
    )
    return await _tags(session, household_id, Tag.id.in_(linked))


async def _wanted_tags(
    session: AsyncSession, household_id: int, tag_ids: Collection[int]
) -> list[Tag]:
    found = await _tags(session, household_id, Tag.id.in_(tag_ids))
    unknown = set(tag_ids) - {tag.id for tag in found}
    if unknown:
        raise InvalidCorrection("no tag has id {}", min(unknown))
    return found


async def _replace_tags(
    session: AsyncSession,
    household_id: int,
    transaction_id: int,
    old: list[Tag],
    new: list[Tag],
) -> None:
    old_ids, new_ids = {tag.id for tag in old}, {tag.id for tag in new}
    await session.execute(
        delete(TransactionTag).where(
            TransactionTag.household_id == household_id,
            TransactionTag.transaction_id == transaction_id,
            TransactionTag.tag_id.in_(old_ids - new_ids),
        )
    )
    repository = HouseholdRepository(session, household_id)
    for tag_id in sorted(new_ids - old_ids):
        repository.add(
            TransactionTag(
                household_id=household_id,
                transaction_id=transaction_id,
                tag_id=tag_id,
            )
        )


async def _parts_of(
    session: AsyncSession, household_id: int, transaction_id: int
) -> list[TransactionAllocation]:
    """The parts of a transaction, in the order they were sent."""
    found = await session.scalars(
        select(TransactionAllocation)
        .where(
            TransactionAllocation.household_id == household_id,
            TransactionAllocation.transaction_id == transaction_id,
        )
        .order_by(TransactionAllocation.id)
    )
    return list(found)


async def _part_tags(
    session: AsyncSession, household_id: int, transaction_id: int
) -> dict[int, list[str]]:
    """The tag names of each tagged part of a transaction, by name."""
    found = await session.execute(
        select(AllocationTag.allocation_id, Tag.name)
        .join(Tag, Tag.id == AllocationTag.tag_id)
        .join(
            TransactionAllocation,
            TransactionAllocation.id == AllocationTag.allocation_id,
        )
        .where(
            AllocationTag.household_id == household_id,
            TransactionAllocation.transaction_id == transaction_id,
        )
        .order_by(func.lower(Tag.name), Tag.id)
    )
    names: dict[int, list[str]] = {}
    for allocation_id, name in found.tuples():
        names.setdefault(allocation_id, []).append(name)
    return names


def _part_snapshot(
    part: Part | TransactionAllocation, tags: list[str]
) -> dict[str, Any]:
    return {
        "amount_minor": part.amount_minor,
        "category_id": part.category_id,
        "person_id": part.person_id,
        "memo": part.memo,
        "tags": tags,
    }


async def _check_parts(
    session: AsyncSession,
    household_id: int,
    row: Transaction,
    parts: Sequence[Part],
) -> None:
    """Refuse parts that *row* cannot be split into."""
    if row.transaction_type not in CLASSIFIABLE_TYPES:
        raise InvalidCorrection(
            "a transaction of type {} cannot be split", row.transaction_type
        )
    sign = (row.amount_minor > 0) - (row.amount_minor < 0)
    if any(part.amount_minor * sign <= 0 for part in parts):
        raise InvalidCorrection(
            "every part needs an amount with the sign of the transaction"
        )
    difference = sum(part.amount_minor for part in parts) - row.amount_minor
    if difference:
        raise InvalidCorrection(
            "the parts are {} {} {} than the transaction",
            from_minor(abs(difference), row.currency),
            row.currency,
            "more" if difference * sign > 0 else "less",
        )
    repository = HouseholdRepository(session, household_id)
    for part in parts:
        await _check_category(session, household_id, part.category_id)
        if part.person_id is None:
            continue
        person = await repository.get(Person, part.person_id)
        if person is None:
            raise InvalidCorrection("no person has id {}", part.person_id)
        if person.kind != "member":
            raise InvalidCorrection(
                "{} is not a member of the household", person.display_name
            )


async def split_transaction(
    session: AsyncSession,
    household_id: int,
    transaction_id: int,
    parts: Sequence[Part],
) -> None:
    """Replace the parts of a transaction; no parts removes the split.

    Raises:
        UnknownTransaction: the household has no such transaction.
        InvalidCorrection: the transaction's type takes no category, the parts
            do not add up to its amount or one is zero or of the other sign, or
            a category, member or tag is unknown.
    """
    # Locked, so that two splits of one transaction cannot both be stored.
    row = await _transaction(session, household_id, transaction_id, lock=True)
    if parts:
        await _check_parts(session, household_id, row, parts)
    tag_ids = frozenset[int]().union(*(part.tag_ids for part in parts))
    wanted = await _wanted_tags(session, household_id, tag_ids)
    old = await _parts_of(session, household_id, row.id)
    held = await _part_tags(session, household_id, row.id)
    before = [_part_snapshot(part, held.get(part.id, [])) for part in old]
    after = [
        _part_snapshot(part, [tag.name for tag in wanted if tag.id in part.tag_ids])
        for part in parts
    ]
    if before == after:
        return
    for stored in old:
        await session.delete(stored)
    repository = HouseholdRepository(session, household_id)
    stored_parts: list[tuple[TransactionAllocation, frozenset[int]]] = []
    for part in parts:
        allocation = TransactionAllocation(
            household_id=household_id,
            transaction_id=row.id,
            amount_minor=part.amount_minor,
            category_id=part.category_id,
            category_source="manual",
            person_id=part.person_id,
            allocation_source="manual",
            memo=part.memo,
        )
        repository.add(allocation)
        stored_parts.append((allocation, part.tag_ids))
    # The new parts need their ids before they can be tagged.
    await session.flush()
    for allocation, wanted_ids in stored_parts:
        for tag_id in sorted(wanted_ids):
            repository.add(
                AllocationTag(
                    household_id=household_id,
                    allocation_id=allocation.id,
                    tag_id=tag_id,
                )
            )
    _audit(
        session,
        household_id,
        "transaction",
        row.id,
        {"allocations": before},
        {"allocations": after},
    )
    await session.flush()


async def correct_transaction(
    session: AsyncSession,
    household_id: int,
    transaction_id: int,
    correction: Correction,
) -> int:
    """Set the category, type, note or tags of one transaction.

    New tags alone neither reclassify nor reconcile. While the transaction is
    split its category and type are locked.

    Returns:
        How many other rows changed category as a result.

    Raises:
        UnknownTransaction: the household has no such transaction.
        InvalidCorrection: the category or a tag is unknown, it is to apply to
            the merchant and the row has none, or it holds a category or type
            and the row is split.
    """
    # Locked, so that the type cannot change beside a split.
    row = await _transaction(session, household_id, transaction_id, lock=True)
    locked = (
        correction.category_id is not None or correction.transaction_type is not None
    )
    if locked and await _parts_of(session, household_id, row.id):
        raise InvalidCorrection("remove the split before changing the category or type")
    repository = HouseholdRepository(session, household_id)
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}

    def change(name: str, attribute: str, value: Any) -> None:
        if getattr(row, attribute) != value:
            before[name] = getattr(row, attribute)
            after[name] = value
            setattr(row, attribute, value)

    # Looked up before any change, so that an unknown tag changes nothing.
    wanted = (
        None
        if correction.tag_ids is None
        else await _wanted_tags(session, household_id, correction.tag_ids)
    )
    merchant: Merchant | None = None
    if correction.apply_to_merchant:
        if row.merchant_id is not None:
            merchant = await repository.get(Merchant, row.merchant_id)
        if merchant is None or correction.category_id is None:
            raise InvalidCorrection("applying to the merchant needs both of them")
    if correction.category_id is not None:
        await _check_category(session, household_id, correction.category_id)
        change("category_id", "category_id", correction.category_id)
        change("category_source", "category_source", "manual")
    if correction.transaction_type is not None:
        change("transaction_type", "transaction_type", correction.transaction_type)
        if row.details.get("type_source") != "manual":
            row.details = {**row.details, "type_source": "manual"}
            after["type_source"] = "manual"
    if correction.set_note:
        change("note", "note", correction.note)
    if wanted is not None:
        held = await _tags_of(session, household_id, row.id)
        if {tag.id for tag in held} != {tag.id for tag in wanted}:
            before["tags"] = [tag.name for tag in held]
            after["tags"] = [tag.name for tag in wanted]
            await _replace_tags(session, household_id, row.id, held, wanted)
    if before or after:
        _audit(session, household_id, "transaction", row.id, before, after)
    if merchant is not None and merchant.default_category_id != row.category_id:
        _audit(
            session,
            household_id,
            "merchant",
            merchant.id,
            {"default_category_id": merchant.default_category_id},
            {"default_category_id": row.category_id},
        )
        merchant.default_category_id = row.category_id
    await session.flush()
    if correction.transaction_type is not None:
        await reconcile_account(session, household_id, row.account_id)
    if merchant is None and correction.transaction_type is None:
        return 0
    return (await classify_household(session, household_id)).changed


async def _held(
    session: AsyncSession, household_id: int, transaction_id: int
) -> Transaction:
    row = await _transaction(session, household_id, transaction_id)
    if row.status != "review":
        raise NotInReview("transaction {} is not held for review", transaction_id)
    return row


async def accept_transaction(
    session: AsyncSession, household_id: int, transaction_id: int
) -> None:
    """Post a row held for review.

    A row no statement holds is then marked as reconciliation marks any other.

    Raises:
        UnknownTransaction: the household has no such transaction.
        NotInReview: the row is not held for review.
    """
    row = await _held(session, household_id, transaction_id)
    row.status = "posted"
    _audit(
        session,
        household_id,
        "transaction",
        row.id,
        {"status": "review"},
        {"status": "posted"},
    )
    await session.flush()
    await reconcile_account(session, household_id, row.account_id)


def _snapshot(row: Transaction) -> dict[str, Any]:
    """Every column of *row*, as JSON holds it."""
    values = {
        attribute.key: getattr(row, attribute.key)
        for attribute in inspect(Transaction).column_attrs
    }
    return {
        key: value.isoformat() if isinstance(value, date) else value
        for key, value in values.items()
    }


async def discard_transaction(
    session: AsyncSession, household_id: int, transaction_id: int
) -> None:
    """Delete a row held for review as a duplicate.

    The rows its files printed stay, attached to nothing, so importing them
    again does not bring it back. The audit event keeps the whole transaction.

    Raises:
        UnknownTransaction: the household has no such transaction.
        NotInReview: the row is not held for review.
    """
    row = await _held(session, household_id, transaction_id)
    tags = await _tags_of(session, household_id, row.id)
    parts = await _parts_of(session, household_id, row.id)
    part_tags = await _part_tags(session, household_id, row.id)
    snapshot = _snapshot(row) | {
        "tags": [tag.name for tag in tags],
        "allocations": [
            _part_snapshot(part, part_tags.get(part.id, [])) for part in parts
        ],
    }
    _audit(session, household_id, "transaction", row.id, snapshot, None)
    await session.execute(
        update(RawTransaction)
        .where(
            RawTransaction.household_id == household_id,
            RawTransaction.transaction_id == row.id,
        )
        .values(transaction_id=None)
    )
    await session.execute(
        delete(ClassificationSuggestion).where(
            ClassificationSuggestion.household_id == household_id,
            ClassificationSuggestion.transaction_id == row.id,
        )
    )
    account_id = row.account_id
    await session.delete(row)
    await session.flush()
    await reconcile_account(session, household_id, account_id)


def _rule_snapshot(rule: ClassificationRule) -> dict[str, Any]:
    return {
        "name": rule.name,
        "priority": rule.priority,
        "conditions": rule.conditions,
        "target_category_id": rule.target_category_id,
        "active": rule.active,
    }


async def _apply(
    session: AsyncSession,
    household_id: int,
    rule: ClassificationRule,
    values: RuleChange,
) -> None:
    """Set *values* on *rule*, refusing what it cannot refer to or apply."""
    repository = HouseholdRepository(session, household_id)
    if "name" in values:
        rule.name = values["name"]
    if "priority" in values:
        rule.priority = values["priority"]
    if "active" in values:
        rule.active = values["active"]
    if "category_id" in values:
        await _check_category(session, household_id, values["category_id"])
        rule.target_category_id = values["category_id"]
    if "conditions" in values:
        conditions = {
            key: value
            for key, value in values["conditions"].items()
            if value is not None and value != ""
        }
        if not conditions:
            raise InvalidCorrection("a rule needs at least one condition")
        for key, model in (("merchant_id", Merchant), ("account_id", Account)):
            wanted = conditions.get(key)
            if isinstance(wanted, int) and await repository.get(model, wanted) is None:
                raise InvalidCorrection("no {} is {}", key, wanted)
        rule.conditions = conditions


async def _reclassify(session: AsyncSession, household_id: int) -> int:
    await session.flush()
    return (await classify_household(session, household_id)).changed


async def _rule(
    session: AsyncSession, household_id: int, rule_id: int
) -> ClassificationRule:
    repository = HouseholdRepository(session, household_id)
    rule = await repository.get(ClassificationRule, rule_id)
    if rule is None:
        raise UnknownRule("no rule has id {}", rule_id)
    return rule


async def create_rule(
    session: AsyncSession, household_id: int, values: RuleChange
) -> tuple[ClassificationRule, int]:
    """Add a rule and re-classify history.

    Without a priority the rule comes after every other one.

    Returns:
        The rule and how many rows changed category or source.

    Raises:
        InvalidCorrection: it has no condition, or names what is not there.
    """
    last = await session.scalar(
        select(func.max(ClassificationRule.priority)).where(
            ClassificationRule.household_id == household_id
        )
    )
    rule = ClassificationRule(
        household_id=household_id,
        priority=(last or 0) + 1,
        active=True,
    )
    await _apply(session, household_id, rule, values)
    HouseholdRepository(session, household_id).add(rule)
    await session.flush()
    _audit(
        session,
        household_id,
        "classification_rule",
        rule.id,
        None,
        _rule_snapshot(rule),
    )
    return rule, await _reclassify(session, household_id)


async def update_rule(
    session: AsyncSession, household_id: int, rule_id: int, values: RuleChange
) -> tuple[ClassificationRule, int]:
    """Change a rule and re-classify history.

    Returns:
        The rule and how many rows changed category or source.

    Raises:
        UnknownRule: the household has no such rule.
        InvalidCorrection: it has no condition, or names what is not there.
    """
    rule = await _rule(session, household_id, rule_id)
    before = _rule_snapshot(rule)
    await _apply(session, household_id, rule, values)
    _audit(
        session,
        household_id,
        "classification_rule",
        rule.id,
        before,
        _rule_snapshot(rule),
    )
    return rule, await _reclassify(session, household_id)


async def delete_rule(session: AsyncSession, household_id: int, rule_id: int) -> int:
    """Delete a rule and re-classify history.

    Returns:
        How many rows changed category or source.

    Raises:
        UnknownRule: the household has no such rule.
    """
    rule = await _rule(session, household_id, rule_id)
    _audit(
        session,
        household_id,
        "classification_rule",
        rule.id,
        _rule_snapshot(rule),
        None,
    )
    await session.delete(rule)
    return await _reclassify(session, household_id)


async def _tag(session: AsyncSession, household_id: int, tag_id: int) -> Tag:
    tag = await HouseholdRepository(session, household_id).get(Tag, tag_id)
    if tag is None:
        raise UnknownTag("no tag has id {}", tag_id)
    return tag


async def _name_and_slug(
    session: AsyncSession, household_id: int, name: str, tag_id: int | None
) -> tuple[str, str]:
    """Return *name* as it is stored and its slug, refusing what cannot be used."""
    name = name.strip()
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise InvalidCorrection("a tag name needs a letter or a digit")
    for other in await _tags(session, household_id, Tag.slug == slug):
        if other.id != tag_id:
            raise InvalidCorrection("the tag {} already has that name", other.name)
    return name, slug


def _tag_snapshot(tag: Tag) -> dict[str, Any]:
    return {"name": tag.name, "slug": tag.slug}


async def create_tag(session: AsyncSession, household_id: int, name: str) -> Tag:
    """Add a tag.

    Raises:
        InvalidCorrection: the name has no slug, or another tag has it.
    """
    name, slug = await _name_and_slug(session, household_id, name, None)
    tag = Tag(household_id=household_id, name=name, slug=slug)
    HouseholdRepository(session, household_id).add(tag)
    await session.flush()
    _audit(session, household_id, "tag", tag.id, None, _tag_snapshot(tag))
    return tag


async def rename_tag(
    session: AsyncSession, household_id: int, tag_id: int, name: str
) -> Tag:
    """Rename a tag. Its rows keep it.

    Raises:
        UnknownTag: the household has no such tag.
        InvalidCorrection: the name has no slug, or another tag has it.
    """
    tag = await _tag(session, household_id, tag_id)
    before = _tag_snapshot(tag)
    tag.name, tag.slug = await _name_and_slug(session, household_id, name, tag_id)
    after = _tag_snapshot(tag)
    if after != before:
        _audit(session, household_id, "tag", tag.id, before, after)
        await session.flush()
    return tag


async def delete_tag(session: AsyncSession, household_id: int, tag_id: int) -> None:
    """Delete a tag and take it off every row and part, with one audit event.

    Raises:
        UnknownTag: the household has no such tag.
    """
    tag = await _tag(session, household_id, tag_id)
    on_whole = select(TransactionTag.transaction_id).where(
        TransactionTag.household_id == household_id,
        TransactionTag.tag_id == tag.id,
    )
    on_parts = (
        select(TransactionAllocation.transaction_id)
        .join(AllocationTag, AllocationTag.allocation_id == TransactionAllocation.id)
        .where(
            AllocationTag.household_id == household_id,
            AllocationTag.tag_id == tag.id,
        )
    )
    tagged = union(on_whole, on_parts).subquery()
    rows = await session.scalars(
        select(tagged.c.transaction_id).order_by(tagged.c.transaction_id)
    )
    before = _tag_snapshot(tag) | {"transaction_ids": list(rows)}
    _audit(session, household_id, "tag", tag.id, before, None)
    # The database removes the links with the tag.
    await session.delete(tag)
    await session.flush()
