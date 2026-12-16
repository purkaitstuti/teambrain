"""Add OAuth identities and support passwordless human accounts.

Revision ID: f1a2b3c4d5e6
Revises: c9e5f0a1b2d3
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "c9e5f0a1b2d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("human_users") as batch_op:
        batch_op.alter_column(
            "password_hash",
            existing_type=sa.Text(),
            nullable=True,
        )

    op.create_table(
        "oauth_identities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("human_user_id", sa.String(length=100), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("provider_user_id", sa.String(length=255), nullable=False),
        sa.Column("provider_email", sa.String(length=320), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "last_login_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["human_user_id"],
            ["human_users.user_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "provider_user_id",
            name="uq_oauth_provider_user",
        ),
    )

    op.create_index(
        op.f("ix_oauth_identities_human_user_id"),
        "oauth_identities",
        ["human_user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_oauth_identities_human_user_id"),
        table_name="oauth_identities",
    )
    op.drop_table("oauth_identities")

    # Existing OAuth-only accounts may have NULL passwords.
    # Do not make password_hash non-nullable again automatically.
