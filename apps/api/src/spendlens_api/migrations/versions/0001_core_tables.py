"""core tables

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def _install_pg_trgm() -> None:
    """Install ``pg_trgm`` once, even when several upgrades run at the same time.

    The lock is held until the migration commits, and is taken only while the
    extension is missing.
    """
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
                PERFORM pg_advisory_xact_lock(hashtext('spendlens.pg_trgm'));
                CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;
            END IF;
        END
        $$
        """
    )


def upgrade() -> None:
    """Apply this revision."""
    _install_pg_trgm()
    op.create_table(
        "households",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("home_currency", sa.CHAR(length=3), nullable=False),
        sa.Column("tax_jurisdiction", sa.String(), nullable=True),
        sa.Column("tax_year_start", sa.String(length=5), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_households")),
    )
    op.create_table(
        "people",
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column(
            "kind", sa.String(), server_default=sa.text("'member'"), nullable=False
        ),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "kind IN ('member', 'external')", name=op.f("ck_people_kind")
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_people_household_id_households"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_people")),
    )
    op.create_table(
        "source_files",
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("original_filename", sa.String(), nullable=False),
        sa.Column("media_type", sa.String(), nullable=False),
        sa.Column("blob_path", sa.String(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("uploaded_by", sa.String(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_source_files_household_id_households"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_files")),
        sa.UniqueConstraint(
            "household_id", "sha256", name=op.f("uq_source_files_household_id")
        ),
    )
    op.create_table(
        "accounts",
        sa.Column("institution", sa.String(), nullable=False),
        sa.Column("account_type", sa.String(), nullable=False),
        sa.Column("last4", sa.CHAR(length=4), nullable=False),
        sa.Column("owner_person_id", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("adapter_name", sa.String(), nullable=False),
        sa.Column("rewards_program", sa.String(), nullable=True),
        sa.Column(
            "annual_fee_minor",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("opened_on", sa.Date(), nullable=True),
        sa.Column("closed_on", sa.Date(), nullable=True),
        sa.Column("statement_close_day", sa.SmallInteger(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "account_type IN ('credit_card', 'checking', 'savings', 'brokerage')",
            name=op.f("ck_accounts_account_type"),
        ),
        sa.CheckConstraint(
            "statement_close_day BETWEEN 1 AND 31",
            name=op.f("ck_accounts_statement_close_day"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_accounts_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_person_id"],
            ["people.id"],
            name=op.f("fk_accounts_owner_person_id_people"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts")),
        sa.UniqueConstraint(
            "household_id", "display_name", name=op.f("uq_accounts_household_id")
        ),
    )
    op.create_table(
        "import_jobs",
        sa.Column("source_file_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("parser_name", sa.String(), nullable=False),
        sa.Column("parser_version", sa.String(), nullable=False),
        sa.Column("source_format", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column(
            "rows_read", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "rows_new", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "rows_matched", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "rows_duplicate", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "rows_skipped", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "exceptions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "source_format IN ('csv', 'ofx', 'pdf')",
            name=op.f("ck_import_jobs_source_format"),
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')",
            name=op.f("ck_import_jobs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_import_jobs_account_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_import_jobs_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["source_file_id"],
            ["source_files.id"],
            name=op.f("fk_import_jobs_source_file_id_source_files"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_jobs")),
    )
    op.create_table(
        "statements",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column(
            "summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("source_file_id", sa.BigInteger(), nullable=False),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_statements_account_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_statements_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["source_file_id"],
            ["source_files.id"],
            name=op.f("fk_statements_source_file_id_source_files"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_statements")),
        sa.UniqueConstraint(
            "account_id",
            "period_start",
            "period_end",
            name=op.f("uq_statements_account_id"),
        ),
    )
    op.create_table(
        "transactions",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("statement_id", sa.BigInteger(), nullable=True),
        sa.Column("txn_date", sa.Date(), nullable=True),
        sa.Column("posting_date", sa.Date(), nullable=True),
        sa.Column(
            "ledger_date",
            sa.Date(),
            sa.Computed("COALESCE(posting_date, txn_date)", persisted=True),
            nullable=False,
        ),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("transaction_type", sa.String(), nullable=False),
        sa.Column("merchant", sa.String(), nullable=True),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=True),
        sa.Column("category_source", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("note", sa.String(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("refund_of_transaction_id", sa.BigInteger(), nullable=True),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "category_source IN ('manual', 'rule', 'merchant', 'suggestion')",
            name=op.f("ck_transactions_category_source"),
        ),
        sa.CheckConstraint(
            "status IN ('unassigned', 'posted', 'review')",
            name=op.f("ck_transactions_status"),
        ),
        sa.CheckConstraint(
            "transaction_type IN ('purchase', 'refund', 'fee', 'interest', 'cash_advance', 'card_payment', 'transfer', 'income', 'adjustment', 'other')",
            name=op.f("ck_transactions_transaction_type"),
        ),
        sa.CheckConstraint(
            "txn_date IS NOT NULL OR posting_date IS NOT NULL",
            name=op.f("ck_transactions_has_date"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_transactions_account_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_transactions_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["refund_of_transaction_id"],
            ["transactions.id"],
            name=op.f("fk_transactions_refund_of_transaction_id_transactions"),
        ),
        sa.ForeignKeyConstraint(
            ["statement_id"],
            ["statements.id"],
            name=op.f("fk_transactions_statement_id_statements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transactions")),
    )
    op.create_index(
        op.f("ix_transactions_account_id"),
        "transactions",
        ["account_id", "ledger_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transactions_category_id"),
        "transactions",
        ["category_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transactions_household_id"),
        "transactions",
        ["household_id", "ledger_date"],
        unique=False,
    )
    op.create_table(
        "raw_transactions",
        sa.Column("import_job_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("source_format", sa.String(), nullable=False),
        sa.Column("row_ref", sa.String(), nullable=False),
        sa.Column(
            "columns",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column(
            "occurrence", sa.Integer(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column("transaction_id", sa.BigInteger(), nullable=True),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "source_format IN ('csv', 'ofx', 'pdf')",
            name=op.f("ck_raw_transactions_source_format"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_raw_transactions_account_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_raw_transactions_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["import_job_id"],
            ["import_jobs.id"],
            name=op.f("fk_raw_transactions_import_job_id_import_jobs"),
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_raw_transactions_transaction_id_transactions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raw_transactions")),
        sa.UniqueConstraint(
            "account_id",
            "source_format",
            "fingerprint",
            name=op.f("uq_raw_transactions_account_id"),
        ),
    )
    op.create_index(
        op.f("ix_raw_transactions_transaction_id"),
        "raw_transactions",
        ["transaction_id"],
        unique=False,
    )
    op.create_index(
        "uq_raw_transactions_transaction_id_source_format",
        "raw_transactions",
        ["transaction_id", "source_format"],
        unique=True,
        postgresql_where=sa.text("transaction_id IS NOT NULL"),
    )


def downgrade() -> None:
    """Revert this revision."""
    op.drop_index(
        "uq_raw_transactions_transaction_id_source_format",
        table_name="raw_transactions",
        postgresql_where=sa.text("transaction_id IS NOT NULL"),
    )
    op.drop_index(
        op.f("ix_raw_transactions_transaction_id"), table_name="raw_transactions"
    )
    op.drop_table("raw_transactions")
    op.drop_index(op.f("ix_transactions_household_id"), table_name="transactions")
    op.drop_index(op.f("ix_transactions_category_id"), table_name="transactions")
    op.drop_index(op.f("ix_transactions_account_id"), table_name="transactions")
    op.drop_table("transactions")
    op.drop_table("statements")
    op.drop_table("import_jobs")
    op.drop_table("accounts")
    op.drop_table("source_files")
    op.drop_table("people")
    op.drop_table("households")
