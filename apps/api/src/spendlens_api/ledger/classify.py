"""Giving each classifiable transaction a category by one precedence.

A manual category is never changed. Otherwise the first matching rule wins,
then the merchant mapping, then an accepted suggestion; a row none of them
covers has no category and is left for review.

The merchant mapping is the first of: the merchant's own default; the fixed
category of a fee, interest or income row; the merchant's MCC; its parent's
default; the category of the brand it is named for; the category hint most of
the merchant's rows carry; the category of a generic word in its name.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from sqlalchemy import exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import (
    Category,
    ClassificationRule,
    ClassificationSuggestion,
    Merchant,
    Transaction,
    TransactionAllocation,
)
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ingest.normalize import clean_merchant
from spendlens_api.ledger.audit import record_event
from spendlens_api.ledger.merchants import (
    brand_category,
    default_category,
    find_word,
)
from spendlens_api.ledger.review import ReviewItem
from spendlens_api.ledger.rules import (
    CONDITION_KEYS,
    InvalidRule,
    Rule,
    TransactionValues,
    rule_matches,
)

__all__ = [
    "CLASSIFIABLE_TYPES",
    "CategorySource",
    "ClassifyResult",
    "Decision",
    "classify_household",
    "decide",
    "load_rules",
    "merchant_category",
    "merchant_names",
    "unclassified_review_items",
]

CLASSIFIABLE_TYPES = (
    "purchase",
    "refund",
    "fee",
    "interest",
    "cash_advance",
    "income",
)

# Per type, the first text the description holds decides; "" always matches.
_FIXED: Mapping[str, Sequence[tuple[str, str]]] = {
    "fee": (("ANNUAL MEMBERSHIP FEE", "fees/annual-fees"), ("", "fees/bank-fees")),
    "interest": (("", "fees/interest"),),
    "income": (
        ("PAYROLL", "income/salary"),
        ("INTEREST", "income/interest-income"),
        ("", "income/other-income"),
    ),
}

CategorySource = Literal["manual", "rule", "merchant", "suggestion"]


@dataclass(frozen=True)
class Decision:
    """A transaction's category, where it came from and the rule, if one."""

    category_id: int | None
    source: CategorySource | None
    rule_id: int | None


@dataclass(frozen=True)
class ClassifyResult:
    """The classifiable rows of a run by where their category comes from.

    `changed` counts the rows whose category or source the run changes.
    """

    manual: int
    rule: int
    merchant: int
    suggestion: int
    unclassified: int
    changed: int


def decide(
    txn: TransactionValues,
    merchant: int | None,
    rules: Iterable[Rule],
    suggestion: int | None,
) -> Decision:
    """Choose the category of one transaction.

    Args:
        txn: The transaction.
        merchant: The category the merchant mapping gives it, if any.
        rules: The household's rules, in any order.
        suggestion: The category of its accepted suggestion, if any.
    """
    if txn.category_source == "manual":
        return Decision(txn.category_id, "manual", None)
    if txn.transaction_type not in CLASSIFIABLE_TYPES:
        return Decision(None, None, None)
    matching = [rule for rule in rules if rule.active and rule_matches(rule, txn)]
    if matching:
        first = min(matching, key=lambda rule: (rule.priority, rule.id))
        return Decision(first.target_category_id, "rule", first.id)
    if merchant is not None:
        return Decision(merchant, "merchant", None)
    if suggestion is not None:
        return Decision(suggestion, "suggestion", None)
    return Decision(None, None, None)


def merchant_category(
    txn: TransactionValues,
    own: int | None,
    inherited: int | None,
    category_ids: Mapping[str, int],
) -> int | None:
    """Return the category the merchant mapping gives a transaction.

    Args:
        txn: The transaction.
        own: The merchant's own default category.
        inherited: What the merchant's MCC, parent, brand, category hint or name
            give.
        category_ids: The household's category ids by slug.
    """
    if own is not None:
        return own
    text = txn.description.upper()
    for wanted, slug in _FIXED.get(txn.transaction_type, ()):
        if wanted in text:
            return category_ids.get(slug, inherited)
    return inherited


def _rule(row: ClassificationRule) -> Rule:
    if unknown := set(row.conditions) - set(CONDITION_KEYS):
        raise InvalidRule(
            "rule {} has unknown conditions: {}", row.id, ", ".join(sorted(unknown))
        )
    return Rule(
        row.id,
        row.priority,
        row.target_category_id,
        active=row.active,
        **row.conditions,
    )


async def load_rules(session: AsyncSession, household_id: int) -> list[Rule]:
    """Return the household's rules, inactive ones included.

    Raises:
        InvalidRule: a stored rule has no condition or an unknown one.
    """
    repository = HouseholdRepository(session, household_id)
    return [_rule(row) for row in await repository.list(ClassificationRule)]


def _common_hints(
    hints: Iterable[tuple[int | None, int | None]],
) -> dict[int, int]:
    """Each merchant's most carried hint, from (merchant, hint) oldest first."""
    counts: defaultdict[int, Counter[int]] = defaultdict(Counter)
    latest: dict[tuple[int, int], int] = {}
    for position, (merchant_id, hint) in enumerate(hints):
        if merchant_id is not None and hint is not None:
            counts[merchant_id][hint] += 1
            latest[merchant_id, hint] = position
    return {
        merchant_id: max(
            found, key=lambda hint: (found[hint], latest[merchant_id, hint])
        )
        for merchant_id, found in counts.items()
    }


async def classify_household(
    session: AsyncSession,
    household_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    dry_run: bool = False,
) -> ClassifyResult:
    """Recompute the category of every row that was not set by hand.

    Each row whose category changes gets an audit event. The caller's
    transaction commits.

    Args:
        session: The session.
        household_id: The household.
        date_from: Only rows posted on or after this date. A row with no posting
            date is taken by its transaction date.
        date_to: Only rows posted on or before this date.
        dry_run: Count what would change and write nothing.

    Raises:
        InvalidRule: a stored rule has no condition or an unknown one.
    """
    repository = HouseholdRepository(session, household_id)
    category_ids = {row.slug: row.id for row in await repository.list(Category)}
    merchants = {row.id: row for row in await repository.list(Merchant)}
    rules = await load_rules(session, household_id)
    suggestions = {
        row.transaction_id: row.category_id
        for row in await repository.list(ClassificationSuggestion)
        if row.status == "accepted"
    }
    # Every row, whatever the dates: the hints come from the whole history.
    rows = (
        await session.execute(
            select(
                Transaction.id,
                Transaction.account_id,
                Transaction.merchant_id,
                Transaction.transaction_type,
                Transaction.amount_minor,
                Transaction.description,
                Transaction.category_id,
                Transaction.category_source,
                Transaction.ledger_date,
                Transaction.details,
            )
            .where(Transaction.household_id == household_id)
            .order_by(Transaction.ledger_date, Transaction.id)
        )
    ).all()
    hints = [category_ids.get(row.details.get("category_hint", "")) for row in rows]
    common = _common_hints(
        (row.merchant_id, hint) for row, hint in zip(rows, hints, strict=True)
    )
    inherited: dict[int, int | None] = {}
    for merchant in merchants.values():
        parent = merchants.get(merchant.parent_merchant_id or 0)
        inherited[merchant.id] = (
            default_category(merchant, category_ids)
            or (parent.default_category_id if parent else None)
            or category_ids.get(brand_category(merchant.canonical_name) or "")
            or common.get(merchant.id)
            or category_ids.get(find_word(merchant.canonical_name) or "")
        )

    counts: Counter[str] = Counter()
    updates: list[dict[str, Any]] = []
    events: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
    for row, hint in zip(rows, hints, strict=True):
        if (date_from is not None and row.ledger_date < date_from) or (
            date_to is not None and row.ledger_date > date_to
        ):
            continue
        txn = TransactionValues(
            row.transaction_type,
            row.amount_minor,
            row.account_id,
            row.merchant_id,
            clean_merchant(row.description),
            row.category_id,
            row.category_source,
        )
        merchant = merchants.get(row.merchant_id or 0)
        mapped = merchant_category(
            txn,
            merchant.default_category_id if merchant else None,
            inherited[merchant.id] if merchant else hint,
            category_ids,
        )
        decision = decide(txn, mapped, rules, suggestions.get(row.id))
        if row.transaction_type in CLASSIFIABLE_TYPES:
            counts[decision.source or "unclassified"] += 1
        if (decision.category_id, decision.source) == (
            row.category_id,
            row.category_source,
        ):
            continue
        updates.append(
            {
                "id": row.id,
                "category_id": decision.category_id,
                "category_source": decision.source,
            }
        )
        if decision.category_id != row.category_id:
            events.append(
                (
                    row.id,
                    {"category_id": row.category_id},
                    {"category_id": decision.category_id, "rule_id": decision.rule_id},
                )
            )

    if updates and not dry_run:
        await session.execute(update(Transaction), updates)
        for transaction_id, before, after in events:
            record_event(
                session,
                household_id,
                actor="system:classify",
                entity_type="transaction",
                entity_id=transaction_id,
                before=before,
                after=after,
                reason=None,
            )
        await session.flush()
    return ClassifyResult(
        manual=counts["manual"],
        rule=counts["rule"],
        merchant=counts["merchant"],
        suggestion=counts["suggestion"],
        unclassified=counts["unclassified"],
        changed=len(updates),
    )


async def unclassified_review_items(
    session: AsyncSession, household_id: int
) -> list[ReviewItem]:
    """List the classifiable rows with no category, largest amount first.

    A split row is left out: its parts have categories.
    """
    split = exists().where(
        TransactionAllocation.household_id == household_id,
        TransactionAllocation.transaction_id == Transaction.id,
    )
    ids = await session.scalars(
        select(Transaction.id)
        .where(
            Transaction.household_id == household_id,
            Transaction.transaction_type.in_(CLASSIFIABLE_TYPES),
            Transaction.category_id.is_(None),
            ~split,
        )
        .order_by(
            func.abs(Transaction.amount_minor).desc(),
            Transaction.ledger_date,
            Transaction.id,
        )
    )
    return [
        ReviewItem("unclassified", (transaction_id,), "no category")
        for transaction_id in ids
    ]


async def merchant_names(
    session: AsyncSession, household_id: int, transaction_ids: Iterable[int]
) -> dict[int, str]:
    """Return the merchant name to show for each of the household's rows.

    A row with no canonical merchant shows its own merchant text.
    """
    rows = await session.execute(
        select(
            Transaction.id,
            func.coalesce(
                Merchant.canonical_name,
                Transaction.merchant,
                Transaction.description,
            ),
        )
        .outerjoin(Merchant, Merchant.id == Transaction.merchant_id)
        .where(
            Transaction.household_id == household_id,
            Transaction.id.in_(list(transaction_ids)),
        )
    )
    return dict(rows.tuples().all())
