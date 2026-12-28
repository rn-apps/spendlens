"""User classification rules, over plain values.

A rule's conditions are all optional, at least one is set, and every set one
must hold.
"""

from __future__ import annotations

from dataclasses import dataclass

from rn_forge.commons.exceptions import AppException

__all__ = [
    "CONDITION_KEYS",
    "InvalidRule",
    "Rule",
    "TransactionValues",
    "rule_matches",
]

CONDITION_KEYS = (
    "merchant_id",
    "description_contains",
    "amount_min_minor",
    "amount_max_minor",
    "account_id",
)


class InvalidRule(AppException, ValueError):
    """A rule cannot be applied as written."""


@dataclass(frozen=True)
class TransactionValues:
    """What classification needs of one transaction.

    `description` is the normalised description.
    """

    transaction_type: str
    amount_minor: int
    account_id: int
    merchant_id: int | None
    description: str
    category_id: int | None
    category_source: str | None


@dataclass(frozen=True)
class Rule:
    """A rule giving matching transactions `target_category_id`.

    Raises:
        InvalidRule: no condition is set. It is a `ValueError`.
    """

    id: int
    priority: int
    target_category_id: int
    merchant_id: int | None = None
    description_contains: str | None = None
    amount_min_minor: int | None = None
    amount_max_minor: int | None = None
    account_id: int | None = None
    active: bool = True

    def __post_init__(self) -> None:
        """Refuse a rule that would match everything."""
        if all(getattr(self, key) in (None, "") for key in CONDITION_KEYS):
            raise InvalidRule("rule {} has no condition", self.id)


def rule_matches(rule: Rule, txn: TransactionValues) -> bool:
    """Whether every condition *rule* sets holds for *txn*.

    Amount bounds are inclusive and compare with the absolute amount. Whether
    the rule is active is the caller's concern.
    """
    amount = abs(txn.amount_minor)
    text = rule.description_contains
    return (
        (rule.merchant_id is None or rule.merchant_id == txn.merchant_id)
        and (text is None or text.casefold() in txn.description.casefold())
        and (rule.amount_min_minor is None or amount >= rule.amount_min_minor)
        and (rule.amount_max_minor is None or amount <= rule.amount_max_minor)
        and (rule.account_id is None or rule.account_id == txn.account_id)
    )
