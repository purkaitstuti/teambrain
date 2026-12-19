"""Add collaboration messaging and AI handoff tables.

Revision ID: j2k3l4m5n6o7
Revises: i1d2e3f4a5b9
Create Date: 2026-12-18
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "j2k3l4m5n6o7"
down_revision: Union[str, None] = "i1d2e3f4a5b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add collaboration fields to discussion_messages table
    op.add_column(
        "discussion_messages",
        sa.Column("recipient_agent_id", sa.String(length=100), nullable=True, index=True),
    )
    op.add_column(
        "discussion_messages",
        sa.Column("message_type", sa.String(length=50), nullable=True, index=True),
    )
    op.add_column(
        "discussion_messages",
        sa.Column("delivery_status", sa.String(length=50), nullable=True, index=True),
    )
    op.add_column(
        "discussion_messages",
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )

    # SQLite does not support ALTER TABLE ADD CONSTRAINT; use batch mode
    with op.batch_alter_table("discussion_messages") as batch_op:
        batch_op.create_foreign_key(
            "fk_discussion_messages_recipient_agent_id",
            "agents",
            ["recipient_agent_id"],
            ["agent_id"],
            ondelete="CASCADE",
        )

    # Create ai_handoffs table for cross-agent task delegation
    op.create_table(
        "ai_handoffs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False, index=True),
        sa.Column("from_agent_id", sa.String(length=100), nullable=False, index=True),
        sa.Column("to_agent_id", sa.String(length=100), nullable=False, index=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, default=""),
        sa.Column("status", sa.String(length=30), nullable=False, default="pending", index=True),
        sa.Column("related_message_id", sa.Integer(), nullable=True, index=True),
        sa.Column("related_memory_id", sa.Integer(), nullable=True, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["from_agent_id"], ["agents.agent_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["to_agent_id"], ["agents.agent_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["related_message_id"], ["discussion_messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["related_memory_id"], ["memories.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("ai_handoffs")
    with op.batch_alter_table("discussion_messages") as batch_op:
        batch_op.drop_constraint(
            "fk_discussion_messages_recipient_agent_id", type_="foreignkey"
        )
    op.drop_column("discussion_messages", "recipient_agent_id")
    op.drop_column("discussion_messages", "message_type")
    op.drop_column("discussion_messages", "delivery_status")
    op.drop_column("discussion_messages", "read_at")
