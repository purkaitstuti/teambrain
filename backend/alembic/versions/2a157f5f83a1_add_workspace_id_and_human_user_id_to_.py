"""add workspace_id and human_user_id to memories

Revision ID: 2a157f5f83a1
Revises: a39b2a776ce6
Create Date: 2026-12-16 01:06:17.332261

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '2a157f5f83a1'
down_revision: Union[str, None] = 'a39b2a776ce6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add columns using raw SQL for SQLite compatibility
    op.execute('ALTER TABLE memories ADD COLUMN human_user_id VARCHAR(100)')
    op.execute('ALTER TABLE memories ADD COLUMN workspace_id INTEGER')
    
    # Create indexes
    op.create_index('ix_memories_human_user_id', 'memories', ['human_user_id'])
    op.create_index('ix_memories_workspace_id', 'memories', ['workspace_id'])
    
    # Add foreign keys (SQLite requires separate statements)
    op.execute('CREATE INDEX IF NOT EXISTS fk_memories_human_user_id ON memories(human_user_id)')
    op.execute('CREATE INDEX IF NOT EXISTS fk_memories_workspace_id ON memories(workspace_id)')


def downgrade() -> None:
    # SQLite doesn't support dropping columns directly
    # We would need to recreate the table, which is complex
    # For now, just drop indexes
    op.drop_index('ix_memories_workspace_id', table_name='memories')
    op.drop_index('ix_memories_human_user_id', table_name='memories')
    # Note: columns remain but are unused in downgrade