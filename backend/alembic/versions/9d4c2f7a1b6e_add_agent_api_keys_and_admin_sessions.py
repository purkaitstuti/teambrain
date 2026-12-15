"""add agent api key credentials and admin sessions

Revision ID: 9d4c2f7a1b6e
Revises: b0a81904c3ae
Create Date: 2026-12-15

Adds nullable credential columns to ``agents`` (only the SHA-256 hash of
an agent API key is stored; existing agents simply have no key until an
administrator issues one) and creates the ``admin_sessions`` table for
hashed administrator session tokens. No existing data is altered.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9d4c2f7a1b6e'
down_revision: Union[str, None] = 'b0a81904c3ae'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('agents', sa.Column('api_key_hash', sa.String(length=64), nullable=True))
    op.create_index(op.f('ix_agents_api_key_hash'), 'agents', ['api_key_hash'], unique=True)
    op.add_column('agents', sa.Column('api_key_created_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('agents', sa.Column('api_key_revoked_at', sa.DateTime(timezone=True), nullable=True))
    op.create_table('admin_sessions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('username', sa.String(length=200), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_admin_sessions_token_hash'), 'admin_sessions', ['token_hash'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_admin_sessions_token_hash'), table_name='admin_sessions')
    op.drop_table('admin_sessions')
    op.drop_column('agents', 'api_key_revoked_at')
    op.drop_column('agents', 'api_key_created_at')
    op.drop_index(op.f('ix_agents_api_key_hash'), table_name='agents')
    op.drop_column('agents', 'api_key_hash')
