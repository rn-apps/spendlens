"""Canonical merchants, the alias patterns that find them and their defaults.

Matching compares the normalised merchant string only: an `exact` alias beats a
`prefix` one, which beats `contains`; then the longer pattern wins, then the
lower id.

The packaged brands and words name well-known merchants and kinds of business.
Their patterns match where the characters beside them are not letters; the
longer pattern wins, then file order.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Any

from rn_forge.commons.exceptions import AppException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import Merchant, MerchantAlias, Transaction
from spendlens_api.db.repository import HouseholdRepository
from spendlens_api.ingest.normalize import clean_merchant

__all__ = [
    "Alias",
    "Brand",
    "UnknownMerchant",
    "Word",
    "add_alias",
    "assign_merchants",
    "brand_category",
    "canonical_name",
    "default_category",
    "find_brand",
    "find_word",
    "read_brands",
    "read_mcc_map",
    "read_words",
    "resolve_alias",
]

# Strongest first.
_KINDS = ("exact", "prefix", "contains")
_PROCESSOR = re.compile(r"^(?:(?:TST|SQ|PY|CTLP|DD|PAYPAL) ?\*|SP )\s*")
_STORE_NUMBER = re.compile(r"#\s*\d+")
_PHONE = re.compile(r"(?:^| )(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}$")
_MASKED = re.compile(r"(?:\*{2,}|(?<![A-Z])X{4,})\d+")
_PAYMENT_WORDS = (("WEB", "PMTS"), ("AUTOPAY",), ("AUTO", "PAY"), ("ACH", "TRAN"))
_STATES = frozenset(
    [
        "AL",
        "AK",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DC",
        "DE",
        "FL",
        "GA",
        "HI",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY",
    ]
)


class UnknownMerchant(AppException):
    """The household has no merchant with the given id."""


@dataclass(frozen=True)
class Alias:
    """A pattern, stored upper-case, that resolves to a merchant."""

    id: int
    merchant_id: int
    pattern: str
    pattern_type: str

    def matches(self, text: str) -> bool:
        """Whether the upper-case *text* fits the pattern."""
        if self.pattern_type == "exact":
            return text == self.pattern
        if self.pattern_type == "prefix":
            return text.startswith(self.pattern)
        return self.pattern in text


def resolve_alias(normalised: str, aliases: Iterable[Alias]) -> Alias | None:
    """Return the strongest alias matching *normalised*, or ``None``."""
    text = normalised.upper()
    return min(
        (alias for alias in aliases if alias.matches(text)),
        key=lambda alias: (
            _KINDS.index(alias.pattern_type),
            -len(alias.pattern),
            alias.id,
        ),
        default=None,
    )


def _has_word(tokens: list[str]) -> bool:
    return any(char.isalpha() for token in tokens for char in token)


def _drop_trailing(tokens: list[str]) -> list[str]:
    """Drop trailing references and payment words for as long as a word stays."""
    while tokens:
        length = next(
            (
                len(phrase)
                for phrase in _PAYMENT_WORDS
                if tuple(tokens[-len(phrase) :]) == phrase
            ),
            1 if any(char.isdigit() for char in tokens[-1]) else 0,
        )
        if not length or not _has_word(tokens[:-length]):
            break
        tokens = tokens[:-length]
    return tokens


def canonical_name(normalised: str) -> str:
    """The readable name of a merchant first seen as *normalised*.

    Drops a payment processor's prefix, store and masked numbers, and a
    trailing phone number or city and state. Only the one word before a state is
    taken as the city. Then drops trailing tokens with a digit and trailing
    payment words such as `AUTOPAY`, as long as a word stays. Returns
    *normalised* if nothing would be left.
    """
    text = _STORE_NUMBER.sub(" ", _PROCESSOR.sub("", normalised))
    text = _MASKED.sub(" ", text)
    words = text.split()
    if len(words) > 1 and words[-1] in _STATES:
        if _PHONE.search(" ".join(words[:-1])):
            words = words[:-1]
        elif len(words) > 2:
            words = words[:-2]
    name = _PHONE.sub("", " ".join(words))
    return " ".join(_drop_trailing(name.split())) or normalised


@dataclass(frozen=True)
class Brand:
    """A well-known merchant: its name, category slug and statement patterns."""

    name: str
    category: str
    patterns: tuple[str, ...]


@dataclass(frozen=True)
class Word:
    """Generic words that name a kind of business, and its category slug."""

    category: str
    patterns: tuple[str, ...]


@cache
def _read_catalog() -> Mapping[str, list[dict[str, Any]]]:
    text = (files("spendlens_api") / "data" / "brands.toml").read_text("utf-8")
    return tomllib.loads(text)


@cache
def read_brands() -> tuple[Brand, ...]:
    """Return the packaged brands in file order."""
    return tuple(
        Brand(entry["name"], entry["category"], tuple(entry["patterns"]))
        for entry in _read_catalog()["brand"]
    )


@cache
def read_words() -> tuple[Word, ...]:
    """Return the packaged words in file order."""
    return tuple(
        Word(entry["category"], tuple(entry["patterns"]))
        for entry in _read_catalog()["word"]
    )


def _longest[Entry: (Brand, Word)](text: str, entries: Iterable[Entry]) -> Entry | None:
    """The entry with the longest pattern in *text*, the first one on a tie."""
    text = text.upper()
    found: Entry | None = None
    length = 0
    for entry in entries:
        for pattern in entry.patterns:
            if (
                len(pattern) > length
                and pattern in text
                and re.search(rf"(?<![A-Z]){re.escape(pattern)}(?![A-Z])", text)
            ):
                found, length = entry, len(pattern)
    return found


def find_brand(text: str) -> Brand | None:
    """Return the brand whose pattern *text* holds, or ``None``."""
    return _longest(text, read_brands())


def find_word(text: str) -> str | None:
    """Return the category slug of a generic word *text* holds, or ``None``."""
    word = _longest(text, read_words())
    return word.category if word else None


def brand_category(name: str) -> str | None:
    """Return the category slug of the brand named *name*, or ``None``."""
    return next((brand.category for brand in read_brands() if brand.name == name), None)


@cache
def read_mcc_map() -> Mapping[str, str]:
    """Return the packaged category slug of each mapped MCC."""
    text = (files("spendlens_api") / "ledger" / "mcc_map.toml").read_text("utf-8")
    return tomllib.loads(text)


def default_category(merchant: Merchant, category_ids: Mapping[str, int]) -> int | None:
    """Return the merchant's own default category, else its MCC's.

    Args:
        merchant: The merchant.
        category_ids: The household's category ids by slug.
    """
    if merchant.default_category_id is not None:
        return merchant.default_category_id
    slug = read_mcc_map().get(merchant.mcc or "")
    return category_ids.get(slug) if slug else None


def _upper(text: str) -> str:
    return " ".join(text.upper().split())


def _matched_text(merchant: str | None, description: str) -> str:
    return _upper(merchant or clean_merchant(description) or description)


async def _aliases(repository: HouseholdRepository) -> list[Alias]:
    return [
        Alias(row.id, row.merchant_id, row.pattern, row.pattern_type)
        for row in await repository.list(MerchantAlias)
    ]


async def _move(session: AsyncSession, merchant_ids: Mapping[int, int]) -> None:
    """Set the merchant of each transaction id, in one statement."""
    if merchant_ids:
        await session.execute(
            update(Transaction),
            [
                {"id": row_id, "merchant_id": merchant_id}
                for row_id, merchant_id in merchant_ids.items()
            ],
        )


async def assign_merchants(session: AsyncSession, household_id: int) -> int:
    """Give every transaction that lacks a merchant one.

    A string no alias matches gets an `exact` alias to the merchant named for its
    brand, else with its canonical name, which is created if the household has
    none.

    Returns:
        How many transactions were given a merchant.
    """
    repository = HouseholdRepository(session, household_id)
    rows = await session.execute(
        select(Transaction.id, Transaction.merchant, Transaction.description)
        .where(
            Transaction.household_id == household_id,
            Transaction.merchant_id.is_(None),
        )
        .order_by(Transaction.id)
    )
    texts = {
        row_id: _matched_text(merchant, description)
        for row_id, merchant, description in rows.tuples()
    }
    aliases = await _aliases(repository)
    merchants = {m.canonical_name: m for m in await repository.list(Merchant)}
    found: dict[str, int] = {}
    unmatched: dict[str, Merchant] = {}
    for text in dict.fromkeys(texts.values()):
        if not text:
            continue
        if alias := resolve_alias(text, aliases):
            found[text] = alias.merchant_id
            continue
        brand = find_brand(text)
        name = brand.name if brand else canonical_name(text)
        if name not in merchants:
            merchants[name] = Merchant(household_id=household_id, canonical_name=name)
            repository.add(merchants[name])
        unmatched[text] = merchants[name]
    await session.flush()
    for text, merchant in unmatched.items():
        found[text] = merchant.id
        repository.add(
            MerchantAlias(
                household_id=household_id,
                merchant_id=merchant.id,
                pattern=text,
                pattern_type="exact",
            )
        )
    await session.flush()
    moves = {row_id: found[text] for row_id, text in texts.items() if text}
    await _move(session, moves)
    return len(moves)


async def add_alias(
    session: AsyncSession,
    household_id: int,
    merchant_id: int,
    pattern: str,
    kind: str,
) -> None:
    """Add an alias, then move the history that now resolves to its merchant.

    A string another alias matches more strongly stays where it is.

    Raises:
        ValueError: *pattern* is blank or *kind* is not `exact`, `prefix` or
            `contains`.
        UnknownMerchant: the household has no such merchant.
    """
    pattern = _upper(pattern)
    if not pattern:
        raise ValueError("an alias needs a pattern")
    if kind not in _KINDS:
        raise ValueError(f"alias kind must be one of {', '.join(_KINDS)}")
    repository = HouseholdRepository(session, household_id)
    if await repository.get(Merchant, merchant_id) is None:
        raise UnknownMerchant("No merchant {}", merchant_id)
    repository.add(
        MerchantAlias(
            household_id=household_id,
            merchant_id=merchant_id,
            pattern=pattern,
            pattern_type=kind,
        )
    )
    await session.flush()
    aliases = await _aliases(repository)
    rows = await session.execute(
        select(
            Transaction.id,
            Transaction.merchant,
            Transaction.description,
            Transaction.merchant_id,
        ).where(Transaction.household_id == household_id)
    )
    moves: dict[int, int] = {}
    for row_id, merchant, description, current in rows.tuples():
        alias = resolve_alias(_matched_text(merchant, description), aliases)
        if alias and alias.merchant_id == merchant_id and current != merchant_id:
            moves[row_id] = merchant_id
    await _move(session, moves)
