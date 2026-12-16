"""Add agent platform, owner_human_user_id, and activity telemetry columns.

Revision ID: h1c2d3e4f5a8
Revises: g1b2c3d4e5f7
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "h1c2d3e4f5a8"
down_revision: Union[str, None] = "g1b2c3d4e5f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch_op:
        batch_op.add_column(
            sa.Column("platform", sa.String(length=50), nullable=False, server_default="custom")
        )
        batch_op.add_column(
            sa.Column("owner_human_user_id", sa.String(length=100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("memories_contributed", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("memories_retrieved", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.create_foreign_key(
            "fk_agents_owner_human_user_id",
            "human_users",
            ["owner_human_user_id"],
            ["user_id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_agents_owner_human_user_id", ["owner_human_user_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("agents") as batch_op:
        batch_op.drop_index("ix_agents_owner_human_user_id")
        batch_op.drop_constraint("fk_agents_owner_human_user_id", type_="foreignkey")
        batch_op.drop_column("memories_retrieved")
        batch_op.drop_column("memories_contributed")
        batch_op.drop_column("last_sync_at")
        batch_op.drop_column("last_active_at")
        batch_op.drop_column("owner_human_user_id")
        batch_op.drop_column("platform")
