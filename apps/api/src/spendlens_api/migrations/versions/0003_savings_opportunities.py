"""Savings opportunities.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "savings_opportunities",
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column(
            "evidence_transaction_ids",
            postgresql.ARRAY(sa.BigInteger()),
            nullable=False,
        ),
        sa.Column("est_annual_effect_minor", sa.BigInteger(), nullable=False),
        sa.Column("assumptions", sa.String(), nullable=False),
        sa.Column("uncertainty", sa.String(), nullable=False),
        sa.Column(
            "status", sa.String(), server_default=sa.text("'proposed'"), nullable=False
        ),
        sa.Column(
            "counted", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("status_note", sa.String(), nullable=True),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "type IN ('unused_subscription', 'duplicated_service', 'creep', "
            "'discretionary_overspend', 'interest_and_fees', 'price_increase')",
            name=op.f("ck_savings_opportunities_type"),
        ),
        sa.CheckConstraint(
            "uncertainty IN ('low', 'medium', 'high')",
            name=op.f("ck_savings_opportunities_uncertainty"),
        ),
        sa.CheckConstraint(
            "status IN ('proposed', 'accepted', 'rejected', 'completed')",
            name=op.f("ck_savings_opportunities_status"),
        ),
        sa.CheckConstraint(
            "est_annual_effect_minor >= 0",
            name=op.f("ck_savings_opportunities_est_annual_effect_minor"),
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_savings_opportunities_household_id_households"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_savings_opportunities")),
        sa.UniqueConstraint(
            "household_id",
            "type",
            "key",
            name=op.f("uq_savings_opportunities_household_id"),
        ),
    )


def downgrade() -> None:
    """Revert this revision."""
    op.drop_table("savings_opportunities")
