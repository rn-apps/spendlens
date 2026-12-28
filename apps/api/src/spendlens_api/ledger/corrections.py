"""The changes a person makes to the ledger.

Each one is audited, then whatever it can affect is recomputed. A category set
by hand is manual, and a type set by hand is remembered, so no later run
replaces either. The caller's transaction commits every function here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, TypedDict

from rn_forge.commons.exceptions import AppException
from sqlalchemy import delete, func, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Account,
    Category,
    ClassificationRule,
    ClassificationSuggestion,
    Merchant,
    RawTransaction,
    Transaction,
)
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ledger.audit import record_event
from spendlens_api.ledger.classify import classify_household
from spendlens_api.ledger.reconcile import reconcile_account

__all__ = [
    "Correction",
    "InvalidCorrection",
    "NotInReview",
    "RuleChange",
    "UnknownRule",
    "UnknownTransaction",
    "accept_transaction",
    "correct_transaction",
    "create_rule",
    "delete_rule",
    "discard_transaction",
    "update_rule",
]

_ACTOR = "web"


class UnknownTransaction(AppException):
    """The household has no transaction with the id."""


class UnknownRule(AppException):
    """The household has no rule with the id."""


class NotInReview(AppException):
    """Only a row held for review can be accepted or discarded."""


class InvalidCorrection(AppException):
    """The change refers to something that is not there, or cannot apply."""


@dataclass(frozen=True)
class Correction:
    """What to change of one transaction. ``None`` leaves a value as it is.

    The note alone can be cleared, so it changes only when ``set_note`` is true.
    ``apply_to_merchant`` also makes the category the merchant's default.
    """

    category_id: int | None = None
    transaction_type: str | None = None
    note: str | None = None
    set_note: bool = False
    apply_to_merchant: bool = False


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
    session: AsyncSession, household_id: int, transaction_id: int
) -> Transaction:
    repository = HouseholdRepository(session, household_id)
    row = await repository.get(Transaction, transaction_id)
    if row is None:
        raise UnknownTransaction("no transaction has id {}", transaction_id)
    return row


async def _check_category(
    session: AsyncSession, household_id: int, category_id: int
) -> None:
    repository = HouseholdRepository(session, household_id)
    if await repository.get(Category, category_id) is None:
        raise InvalidCorrection("no category has id {}", category_id)


async def correct_transaction(
    session: AsyncSession,
    household_id: int,
    transaction_id: int,
    correction: Correction,
) -> int:
    """Set the category, type or note of one transaction.

    Returns:
        How many other rows changed category as a result.

    Raises:
        UnknownTransaction: the household has no such transaction.
        InvalidCorrection: the category is unknown, or it is to apply to the
            merchant and the row has none.
    """
    row = await _transaction(session, household_id, transaction_id)
    repository = HouseholdRepository(session, household_id)
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}

    def change(name: str, attribute: str, value: Any) -> None:
        if getattr(row, attribute) != value:
            before[name] = getattr(row, attribute)
            after[name] = value
            setattr(row, attribute, value)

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
    _audit(session, household_id, "transaction", row.id, _snapshot(row), None)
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
