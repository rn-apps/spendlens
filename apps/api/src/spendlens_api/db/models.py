"""SQLAlchemy models of the ledger schema.

Money is an integer number of minor units in a ``*_minor`` column, with its
currency beside it. A JSON ``metadata`` column is the ``details`` attribute.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from rn_forge.sqlalchemy import AuditMixin, Base, UTCDateTime
from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

__all__ = [
    "Account",
    "AllocationTag",
    "AuditEvent",
    "Base",
    "Category",
    "ClassificationRule",
    "ClassificationSuggestion",
    "Household",
    "HouseholdScoped",
    "ImportJob",
    "Merchant",
    "MerchantAlias",
    "Person",
    "RawTransaction",
    "ReconciliationException",
    "SavingsOpportunity",
    "SourceFile",
    "Statement",
    "Tag",
    "Transaction",
    "TransactionAllocation",
    "TransactionTag",
    "TransferLink",
]

_SOURCE_FORMATS = ("csv", "ofx", "pdf")


def _one_of(column: str, *values: str) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


def _json_object() -> Mapped[dict[str, Any]]:
    return mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))


def _count() -> Mapped[int]:
    return mapped_column(Integer, default=0, server_default=text("0"))


class _Entity(AuditMixin):
    """The identity key and audit columns every table carries."""

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)


class HouseholdScoped(_Entity):
    """A row that belongs to one household."""

    household_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("households.id"))


class Household(_Entity, Base):
    """A household: the owner of every other row."""

    __tablename__ = "households"

    name: Mapped[str] = mapped_column(String)
    home_currency: Mapped[str] = mapped_column(CHAR(3))
    tax_jurisdiction: Mapped[str | None] = mapped_column(String)
    tax_year_start: Mapped[str | None] = mapped_column(String(5))


class Person(HouseholdScoped, Base):
    """A household member, or an external person the household pays for."""

    __tablename__ = "people"
    __table_args__ = (_one_of("kind", "member", "external"),)

    display_name: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(
        String, default="member", server_default=text("'member'")
    )


class Account(HouseholdScoped, Base):
    """A card, bank or brokerage account."""

    __tablename__ = "accounts"
    __table_args__ = (
        _one_of("account_type", "credit_card", "checking", "savings", "brokerage"),
        CheckConstraint(
            "statement_close_day BETWEEN 1 AND 31", name="statement_close_day"
        ),
        UniqueConstraint("household_id", "display_name"),
    )

    institution: Mapped[str] = mapped_column(String)
    account_type: Mapped[str] = mapped_column(String)
    last4: Mapped[str] = mapped_column(CHAR(4))
    owner_person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id"))
    currency: Mapped[str] = mapped_column(CHAR(3))
    display_name: Mapped[str] = mapped_column(String)
    adapter_name: Mapped[str] = mapped_column(String)
    rewards_program: Mapped[str | None] = mapped_column(String)
    annual_fee_minor: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default=text("0")
    )
    opened_on: Mapped[date | None] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    statement_close_day: Mapped[int | None] = mapped_column(SmallInteger)
    details: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, default=dict, server_default=text("'{}'::jsonb")
    )


class SourceFile(HouseholdScoped, Base):
    """An imported file, identified by the hash of its content."""

    __tablename__ = "source_files"
    __table_args__ = (UniqueConstraint("household_id", "sha256"),)

    sha256: Mapped[str] = mapped_column(CHAR(64))
    original_filename: Mapped[str] = mapped_column(String)
    media_type: Mapped[str] = mapped_column(String)
    blob_path: Mapped[str | None] = mapped_column(String)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    uploaded_by: Mapped[str | None] = mapped_column(String)
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ImportJob(HouseholdScoped, Base):
    """One run of a parser over a source file."""

    __tablename__ = "import_jobs"
    __table_args__ = (
        _one_of("source_format", *_SOURCE_FORMATS),
        _one_of("status", "running", "succeeded", "failed"),
    )

    source_file_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("source_files.id")
    )
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"))
    parser_name: Mapped[str] = mapped_column(String)
    parser_version: Mapped[str] = mapped_column(String)
    source_format: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)
    rows_read: Mapped[int] = _count()
    rows_new: Mapped[int] = _count()
    rows_matched: Mapped[int] = _count()
    rows_duplicate: Mapped[int] = _count()
    rows_skipped: Mapped[int] = _count()
    exceptions: Mapped[list[Any]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Statement(HouseholdScoped, Base):
    """One statement period of an account, with the PDF summary figures."""

    __tablename__ = "statements"
    __table_args__ = (UniqueConstraint("account_id", "period_start", "period_end"),)

    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    summary: Mapped[dict[str, Any]] = _json_object()
    source_file_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("source_files.id")
    )


class RawTransaction(HouseholdScoped, Base):
    """A row as one file format printed it, linked to its ledger transaction."""

    __tablename__ = "raw_transactions"
    __table_args__ = (
        _one_of("source_format", *_SOURCE_FORMATS),
        UniqueConstraint("account_id", "source_format", "fingerprint"),
        Index(
            "uq_raw_transactions_transaction_id_source_format",
            "transaction_id",
            "source_format",
            unique=True,
            postgresql_where=text("transaction_id IS NOT NULL"),
        ),
    )

    import_job_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("import_jobs.id"))
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"))
    source_format: Mapped[str] = mapped_column(String)
    row_ref: Mapped[str] = mapped_column(String)
    columns: Mapped[dict[str, Any]] = _json_object()
    fingerprint: Mapped[str] = mapped_column(String)
    occurrence: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1")
    )
    transaction_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("transactions.id"), index=True
    )


class Transaction(HouseholdScoped, Base):
    """A ledger transaction. Negative amounts leave the household."""

    __tablename__ = "transactions"
    __table_args__ = (
        _one_of(
            "transaction_type",
            "purchase",
            "refund",
            "fee",
            "interest",
            "cash_advance",
            "card_payment",
            "transfer",
            "income",
            "adjustment",
            "other",
        ),
        _one_of("category_source", "manual", "rule", "merchant", "suggestion"),
        _one_of("status", "unassigned", "posted", "review"),
        CheckConstraint(
            "txn_date IS NOT NULL OR posting_date IS NOT NULL", name="has_date"
        ),
        Index(None, "household_id", "ledger_date"),
        Index(None, "account_id", "ledger_date"),
    )

    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"))
    statement_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("statements.id")
    )
    txn_date: Mapped[date | None] = mapped_column(Date)
    posting_date: Mapped[date | None] = mapped_column(Date)
    ledger_date: Mapped[date] = mapped_column(
        Date, Computed("COALESCE(posting_date, txn_date)", persisted=True)
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3))
    transaction_type: Mapped[str] = mapped_column(String)
    merchant: Mapped[str | None] = mapped_column(String)
    merchant_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("merchants.id"), index=True
    )
    description: Mapped[str] = mapped_column(String)
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id"), index=True
    )
    category_source: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)
    note: Mapped[str | None] = mapped_column(String)
    details: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    refund_of_transaction_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("transactions.id")
    )


class Tag(HouseholdScoped, Base):
    """A label the household puts on transactions."""

    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("household_id", "slug"),)

    name: Mapped[str] = mapped_column(String)
    slug: Mapped[str] = mapped_column(String)


class TransactionTag(HouseholdScoped, Base):
    """One tag on one transaction. It goes when either of them does."""

    __tablename__ = "transaction_tags"
    __table_args__ = (UniqueConstraint("transaction_id", "tag_id"),)

    transaction_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transactions.id", ondelete="CASCADE")
    )
    tag_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tags.id", ondelete="CASCADE"), index=True
    )


class TransactionAllocation(HouseholdScoped, Base):
    """One part of a split transaction. It goes when the transaction does.

    At commit the database checks that a transaction's parts, if it has any, add
    up to its amount and each have its sign. A part without a person is for the
    account's owner.
    """

    __tablename__ = "transaction_allocations"
    __table_args__ = (
        CheckConstraint("amount_minor <> 0", name="amount_minor"),
        _one_of("category_source", "manual", "rule", "merchant", "suggestion"),
        _one_of("allocation_source", "manual", "rule", "module"),
    )

    transaction_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transactions.id", ondelete="CASCADE"), index=True
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    category_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("categories.id"))
    category_source: Mapped[str] = mapped_column(String)
    person_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("people.id"))
    allocation_source: Mapped[str] = mapped_column(String)
    memo: Mapped[str | None] = mapped_column(String)


class AllocationTag(HouseholdScoped, Base):
    """One tag on one part of a split. It goes when either of them does."""

    __tablename__ = "allocation_tags"
    __table_args__ = (UniqueConstraint("allocation_id", "tag_id"),)

    allocation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transaction_allocations.id", ondelete="CASCADE")
    )
    tag_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tags.id", ondelete="CASCADE"), index=True
    )


class TransferLink(HouseholdScoped, Base):
    """The two sides of one transfer. A transaction is in at most one link."""

    __tablename__ = "transfer_links"
    __table_args__ = (_one_of("match_method", "auto", "rule", "manual"),)

    outflow_txn_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transactions.id"), unique=True
    )
    inflow_txn_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transactions.id"), unique=True
    )
    match_method: Mapped[str] = mapped_column(String)
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3))


class Category(HouseholdScoped, Base):
    """A spending category. The database allows two levels only."""

    __tablename__ = "categories"
    __table_args__ = (
        _one_of("kind", "essential", "discretionary"),
        UniqueConstraint("household_id", "slug"),
    )

    slug: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id")
    )
    kind: Mapped[str] = mapped_column(String)
    archived: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )


class Merchant(HouseholdScoped, Base):
    """A canonical merchant. The database allows two levels only."""

    __tablename__ = "merchants"
    __table_args__ = (
        _one_of("kind", "business", "financial", "person", "employer", "government"),
        UniqueConstraint("household_id", "canonical_name"),
    )

    canonical_name: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(
        String, default="business", server_default=text("'business'")
    )
    mcc: Mapped[str | None] = mapped_column(CHAR(4))
    default_category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id")
    )
    parent_merchant_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("merchants.id")
    )


class MerchantAlias(HouseholdScoped, Base):
    """A pattern that resolves a normalised merchant string to a merchant."""

    __tablename__ = "merchant_aliases"
    __table_args__ = (_one_of("pattern_type", "exact", "prefix", "contains"),)

    merchant_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("merchants.id"))
    pattern: Mapped[str] = mapped_column(String)
    pattern_type: Mapped[str] = mapped_column(String)


class ClassificationRule(HouseholdScoped, Base):
    """A rule that gives matching transactions a category."""

    __tablename__ = "classification_rules"

    name: Mapped[str | None] = mapped_column(String)
    priority: Mapped[int] = mapped_column(Integer)
    conditions: Mapped[dict[str, Any]] = _json_object()
    target_category_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("categories.id")
    )
    active: Mapped[bool] = mapped_column(Boolean)


class ClassificationSuggestion(HouseholdScoped, Base):
    """A proposed category for one transaction, awaiting a decision."""

    __tablename__ = "classification_suggestions"
    __table_args__ = (
        _one_of("source", "rule", "llm"),
        _one_of("status", "pending", "accepted", "rejected"),
    )

    transaction_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transactions.id")
    )
    source: Mapped[str] = mapped_column(String)
    model_version: Mapped[str | None] = mapped_column(String)
    category_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("categories.id"))
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    status: Mapped[str] = mapped_column(String)


class ReconciliationException(HouseholdScoped, Base):
    """A statement term whose imported rows disagree with the statement."""

    __tablename__ = "reconciliation_exceptions"
    __table_args__ = (_one_of("status", "open", "resolved", "cleared"),)

    statement_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("statements.id"))
    term: Mapped[str] = mapped_column(String)
    expected_minor: Mapped[int] = mapped_column(BigInteger)
    actual_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3))
    status: Mapped[str] = mapped_column(String)
    resolution_note: Mapped[str | None] = mapped_column(String)


class SavingsOpportunity(HouseholdScoped, Base):
    """A way to save, with the transactions that justify it."""

    __tablename__ = "savings_opportunities"
    __table_args__ = (
        _one_of(
            "type",
            "unused_subscription",
            "duplicated_service",
            "creep",
            "discretionary_overspend",
            "interest_and_fees",
            "price_increase",
        ),
        _one_of("uncertainty", "low", "medium", "high"),
        _one_of("status", "proposed", "accepted", "rejected", "completed"),
        CheckConstraint("est_annual_effect_minor >= 0", name="est_annual_effect_minor"),
        UniqueConstraint("household_id", "type", "key"),
    )

    type: Mapped[str] = mapped_column(String)
    key: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    evidence_transaction_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger))
    est_annual_effect_minor: Mapped[int] = mapped_column(BigInteger)
    assumptions: Mapped[str] = mapped_column(String)
    uncertainty: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, server_default=text("'proposed'"))
    counted: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    status_note: Mapped[str | None] = mapped_column(String)


class AuditEvent(HouseholdScoped, Base):
    """A record of who changed what, and why."""

    __tablename__ = "audit_events"

    actor: Mapped[str] = mapped_column(String)
    entity_type: Mapped[str] = mapped_column(String)
    entity_id: Mapped[int] = mapped_column(BigInteger)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    reason: Mapped[str | None] = mapped_column(String)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
