"""The parts of a split transaction.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _parts_add_up() -> None:
    """Refuse a commit that leaves parts that do not add up to their transaction.

    The triggers are deferred, so that all the parts can change together. Each
    part must also have the sign of its transaction. A transaction without parts
    passes. ``SET search_path FROM CURRENT`` keeps the function reading the
    schema it was created in.
    """
    op.execute(
        """
        CREATE FUNCTION transaction_allocations_add_up() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        DECLARE
            touched bigint[];
        BEGIN
            IF TG_TABLE_NAME = 'transactions' THEN
                touched := ARRAY[NEW.id];
            ELSIF TG_OP = 'INSERT' THEN
                touched := ARRAY[NEW.transaction_id];
            ELSIF TG_OP = 'DELETE' THEN
                touched := ARRAY[OLD.transaction_id];
            ELSE
                touched := ARRAY[OLD.transaction_id, NEW.transaction_id];
            END IF;
            IF EXISTS (
                SELECT 1 FROM transactions t
                JOIN transaction_allocations a ON a.transaction_id = t.id
                WHERE t.id = ANY (touched)
                GROUP BY t.id
                HAVING sum(a.amount_minor) <> t.amount_minor
                    OR bool_or(sign(a.amount_minor) <> sign(t.amount_minor))
            ) THEN
                RAISE EXCEPTION 'the parts of a transaction must add up to it'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER transaction_allocations_add_up
        AFTER INSERT OR UPDATE OR DELETE ON transaction_allocations
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION transaction_allocations_add_up()
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER transactions_allocations_add_up
        AFTER UPDATE OF amount_minor ON transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION transaction_allocations_add_up()
        """
    )


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "transaction_allocations",
        sa.Column("transaction_id", sa.BigInteger(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=False),
        sa.Column("category_source", sa.String(), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=True),
        sa.Column("allocation_source", sa.String(), nullable=False),
        sa.Column("memo", sa.String(), nullable=True),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "amount_minor <> 0",
            name=op.f("ck_transaction_allocations_amount_minor"),
        ),
        sa.CheckConstraint(
            "category_source IN ('manual', 'rule', 'merchant', 'suggestion')",
            name=op.f("ck_transaction_allocations_category_source"),
        ),
        sa.CheckConstraint(
            "allocation_source IN ('manual', 'rule', 'module')",
            name=op.f("ck_transaction_allocations_allocation_source"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_transaction_allocations_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_transaction_allocations_transaction_id_transactions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_transaction_allocations_category_id_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_transaction_allocations_person_id_people"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transaction_allocations")),
    )
    op.create_index(
        op.f("ix_transaction_allocations_transaction_id"),
        "transaction_allocations",
        ["transaction_id"],
    )
    _parts_add_up()


def downgrade() -> None:
    """Revert this revision."""
    op.execute("DROP TRIGGER transactions_allocations_add_up ON transactions")
    op.execute("DROP TRIGGER transaction_allocations_add_up ON transaction_allocations")
    op.execute("DROP FUNCTION transaction_allocations_add_up()")
    op.drop_table("transaction_allocations")
