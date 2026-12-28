"""ledger tables

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None


def _two_levels_only(table: str, parent: str) -> None:
    """Reject a row of *table* that would make its tree deeper than two levels.

    ``SET search_path FROM CURRENT`` keeps the function reading the schema it
    was created in. Locking the parent row serialises concurrent re-parenting.
    """
    op.execute(
        f"""
        CREATE FUNCTION {table}_two_levels() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        DECLARE
            grandparent bigint;
        BEGIN
            IF NEW.{parent} IS NULL THEN
                RETURN NEW;
            END IF;
            SELECT {parent} INTO grandparent FROM {table}
                WHERE id = NEW.{parent} FOR NO KEY UPDATE;
            IF NEW.{parent} = NEW.id
                OR grandparent IS NOT NULL
                OR EXISTS (SELECT 1 FROM {table} WHERE {parent} = NEW.id)
            THEN
                RAISE EXCEPTION '{table} allow two levels only'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER {table}_two_levels
        BEFORE INSERT OR UPDATE OF {parent} ON {table}
        FOR EACH ROW EXECUTE FUNCTION {table}_two_levels()
        """
    )


def _one_link_per_transaction() -> None:
    """Reject a transfer link that reuses a transaction as its other side.

    The unique constraints cover reuse on the same side. Locking both
    transactions serialises concurrent links.
    """
    op.execute(
        """
        CREATE FUNCTION transfer_links_one_per_transaction() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        BEGIN
            PERFORM 1 FROM transactions
                WHERE id IN (NEW.outflow_txn_id, NEW.inflow_txn_id)
                ORDER BY id FOR NO KEY UPDATE;
            IF EXISTS (
                SELECT 1 FROM transfer_links
                WHERE id <> NEW.id
                    AND (inflow_txn_id = NEW.outflow_txn_id
                        OR outflow_txn_id = NEW.inflow_txn_id)
            ) THEN
                RAISE EXCEPTION 'transaction is already in a transfer link'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER transfer_links_one_per_transaction
        BEFORE INSERT OR UPDATE OF outflow_txn_id, inflow_txn_id ON transfer_links
        FOR EACH ROW EXECUTE FUNCTION transfer_links_one_per_transaction()
        """
    )


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "audit_events",
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("entity_type", sa.String(), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "before",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "after",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_audit_events_household_id_households"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_table(
        "categories",
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("parent_id", sa.BigInteger(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column(
            "archived", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "kind IN ('essential', 'discretionary')", name=op.f("ck_categories_kind")
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_categories_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["categories.id"],
            name=op.f("fk_categories_parent_id_categories"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.UniqueConstraint(
            "household_id", "slug", name=op.f("uq_categories_household_id")
        ),
    )
    op.create_table(
        "classification_rules",
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column(
            "conditions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("target_category_id", sa.BigInteger(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_classification_rules_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["target_category_id"],
            ["categories.id"],
            name=op.f("fk_classification_rules_target_category_id_categories"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_classification_rules")),
    )
    op.create_table(
        "merchants",
        sa.Column("canonical_name", sa.String(), nullable=False),
        sa.Column(
            "kind", sa.String(), server_default=sa.text("'business'"), nullable=False
        ),
        sa.Column("mcc", sa.CHAR(length=4), nullable=True),
        sa.Column("default_category_id", sa.BigInteger(), nullable=True),
        sa.Column("parent_merchant_id", sa.BigInteger(), nullable=True),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "kind IN ('business', 'financial', 'person', 'employer', 'government')",
            name=op.f("ck_merchants_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["default_category_id"],
            ["categories.id"],
            name=op.f("fk_merchants_default_category_id_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_merchants_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_merchant_id"],
            ["merchants.id"],
            name=op.f("fk_merchants_parent_merchant_id_merchants"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_merchants")),
        sa.UniqueConstraint(
            "household_id", "canonical_name", name=op.f("uq_merchants_household_id")
        ),
    )
    op.create_table(
        "merchant_aliases",
        sa.Column("merchant_id", sa.BigInteger(), nullable=False),
        sa.Column("pattern", sa.String(), nullable=False),
        sa.Column("pattern_type", sa.String(), nullable=False),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "pattern_type IN ('exact', 'prefix', 'contains')",
            name=op.f("ck_merchant_aliases_pattern_type"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_merchant_aliases_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["merchant_id"],
            ["merchants.id"],
            name=op.f("fk_merchant_aliases_merchant_id_merchants"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_merchant_aliases")),
    )
    op.create_table(
        "reconciliation_exceptions",
        sa.Column("statement_id", sa.BigInteger(), nullable=False),
        sa.Column("term", sa.String(), nullable=False),
        sa.Column("expected_minor", sa.BigInteger(), nullable=False),
        sa.Column("actual_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("resolution_note", sa.String(), nullable=True),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'resolved', 'cleared')",
            name=op.f("ck_reconciliation_exceptions_status"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_reconciliation_exceptions_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["statement_id"],
            ["statements.id"],
            name=op.f("fk_reconciliation_exceptions_statement_id_statements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reconciliation_exceptions")),
    )
    op.create_table(
        "classification_suggestions",
        sa.Column("transaction_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("model_version", sa.String(), nullable=True),
        sa.Column("category_id", sa.BigInteger(), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "source IN ('rule', 'llm')",
            name=op.f("ck_classification_suggestions_source"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected')",
            name=op.f("ck_classification_suggestions_status"),
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_classification_suggestions_category_id_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_classification_suggestions_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_classification_suggestions_transaction_id_transactions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_classification_suggestions")),
    )
    op.create_table(
        "transfer_links",
        sa.Column("outflow_txn_id", sa.BigInteger(), nullable=False),
        sa.Column("inflow_txn_id", sa.BigInteger(), nullable=False),
        sa.Column("match_method", sa.String(), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "match_method IN ('auto', 'rule', 'manual')",
            name=op.f("ck_transfer_links_match_method"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_transfer_links_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["inflow_txn_id"],
            ["transactions.id"],
            name=op.f("fk_transfer_links_inflow_txn_id_transactions"),
        ),
        sa.ForeignKeyConstraint(
            ["outflow_txn_id"],
            ["transactions.id"],
            name=op.f("fk_transfer_links_outflow_txn_id_transactions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transfer_links")),
        sa.UniqueConstraint(
            "inflow_txn_id", name=op.f("uq_transfer_links_inflow_txn_id")
        ),
        sa.UniqueConstraint(
            "outflow_txn_id", name=op.f("uq_transfer_links_outflow_txn_id")
        ),
    )
    op.add_column(
        "transactions", sa.Column("merchant_id", sa.BigInteger(), nullable=True)
    )
    op.create_index(
        op.f("ix_transactions_merchant_id"),
        "transactions",
        ["merchant_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_transactions_category_id_categories"),
        "transactions",
        "categories",
        ["category_id"],
        ["id"],
    )
    op.create_foreign_key(
        op.f("fk_transactions_merchant_id_merchants"),
        "transactions",
        "merchants",
        ["merchant_id"],
        ["id"],
    )
    _two_levels_only("categories", "parent_id")
    _two_levels_only("merchants", "parent_merchant_id")
    _one_link_per_transaction()


def downgrade() -> None:
    """Revert this revision."""
    op.drop_constraint(
        op.f("fk_transactions_merchant_id_merchants"),
        "transactions",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_transactions_category_id_categories"),
        "transactions",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_transactions_merchant_id"), table_name="transactions")
    op.drop_column("transactions", "merchant_id")
    op.drop_table("transfer_links")
    op.drop_table("classification_suggestions")
    op.drop_table("reconciliation_exceptions")
    op.drop_table("merchant_aliases")
    op.drop_table("merchants")
    op.drop_table("classification_rules")
    op.drop_table("categories")
    op.drop_table("audit_events")
    for function in (
        "categories_two_levels",
        "merchants_two_levels",
        "transfer_links_one_per_transaction",
    ):
        op.execute(f"DROP FUNCTION {function}()")
