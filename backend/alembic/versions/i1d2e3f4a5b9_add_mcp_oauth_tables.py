"""Add mcp_oauth_codes and mcp_oauth_tokens tables for MCP OAuth 2.1.

Revision ID: i1d2e3f4a5b9
Revises: h1c2d3e4f5a8
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "i1d2e3f4a5b9"
down_revision: Union[str, None] = "h1c2d3e4f5a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mcp_oauth_codes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("agent_id", sa.String(length=100), nullable=False),
        sa.Column("agent_key_hash", sa.String(length=64), nullable=False),
        sa.Column("client_id", sa.String(length=200), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("code_challenge", sa.String(length=255), nullable=True),
        sa.Column("code_challenge_method", sa.String(length=20), nullable=True),
        sa.Column("scope", sa.String(length=200), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.agent_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mcp_oauth_codes_code_hash", "mcp_oauth_codes", ["code_hash"], unique=True)
    op.create_index("ix_mcp_oauth_codes_agent_id", "mcp_oauth_codes", ["agent_id"], unique=False)

    op.create_table(
        "mcp_oauth_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("agent_id", sa.String(length=100), nullable=False),
        sa.Column("agent_key_hash", sa.String(length=64), nullable=False),
        sa.Column("client_id", sa.String(length=200), nullable=False),
        sa.Column("scope", sa.String(length=200), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.agent_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mcp_oauth_tokens_token_hash", "mcp_oauth_tokens", ["token_hash"], unique=True)
    op.create_index("ix_mcp_oauth_tokens_agent_id", "mcp_oauth_tokens", ["agent_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_mcp_oauth_tokens_agent_id", table_name="mcp_oauth_tokens")
    op.drop_index("ix_mcp_oauth_tokens_token_hash", table_name="mcp_oauth_tokens")
    op.drop_table("mcp_oauth_tokens")
    op.drop_index("ix_mcp_oauth_codes_agent_id", table_name="mcp_oauth_codes")
    op.drop_index("ix_mcp_oauth_codes_code_hash", table_name="mcp_oauth_codes")
    op.drop_table("mcp_oauth_codes")
