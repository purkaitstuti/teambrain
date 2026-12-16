"""Add workspace_invites table for searching and inviting profiles to projects.

Revision ID: g1b2c3d4e5f7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "g1b2c3d4e5f7"
down_revision: Union[str, None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "workspace_invites",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("invite_id", sa.String(length=100), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("invited_human_user_id", sa.String(length=100), nullable=False),
        sa.Column("invited_by_user_id", sa.String(length=100), nullable=False),
        sa.Column(
            "role",
            sa.Enum("OWNER", "ADMIN", "MEMBER", "VIEWER", name="membershiprole", create_type=False),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["human_users.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_human_user_id"], ["human_users.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_workspace_invites_invite_id"), "workspace_invites", ["invite_id"], unique=True)
    op.create_index(op.f("ix_workspace_invites_workspace_id"), "workspace_invites", ["workspace_id"], unique=False)
    op.create_index(
        op.f("ix_workspace_invites_invited_human_user_id"),
        "workspace_invites",
        ["invited_human_user_id"],
        unique=False,
    )
    op.create_index(op.f("ix_workspace_invites_status"), "workspace_invites", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_workspace_invites_status"), table_name="workspace_invites")
    op.drop_index(op.f("ix_workspace_invites_invited_human_user_id"), table_name="workspace_invites")
    op.drop_index(op.f("ix_workspace_invites_workspace_id"), table_name="workspace_invites")
    op.drop_index(op.f("ix_workspace_invites_invite_id"), table_name="workspace_invites")
    op.drop_table("workspace_invites")
