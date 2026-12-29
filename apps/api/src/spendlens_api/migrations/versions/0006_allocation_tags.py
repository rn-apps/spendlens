"""Tags on the parts of a split.

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "allocation_tags",
        sa.Column("allocation_id", sa.BigInteger(), nullable=False),
        sa.Column("tag_id", sa.BigInteger(), nullable=False),
        sa.Column("household_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["households.id"],
            name=op.f("fk_allocation_tags_household_id_households"),
        ),
        sa.ForeignKeyConstraint(
            ["allocation_id"],
            ["transaction_allocations.id"],
            name=op.f("fk_allocation_tags_allocation_id_transaction_allocations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"],
            ["tags.id"],
            name=op.f("fk_allocation_tags_tag_id_tags"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_allocation_tags")),
        sa.UniqueConstraint(
            "allocation_id",
            "tag_id",
            name=op.f("uq_allocation_tags_allocation_id"),
        ),
    )
    op.create_index(op.f("ix_allocation_tags_tag_id"), "allocation_tags", ["tag_id"])


def downgrade() -> None:
    """Revert this revision."""
    op.drop_table("allocation_tags")
