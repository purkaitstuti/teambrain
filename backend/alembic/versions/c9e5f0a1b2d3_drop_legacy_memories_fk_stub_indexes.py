"""drop legacy fk_* stub indexes on memories

Revision ID: c9e5f0a1b2d3
Revises: b8c4d9e2f071
Create Date: 2026-12-16

Revision ``2a157f5f83a1`` created indexes named
``fk_memories_human_user_id`` / ``fk_memories_workspace_id`` (they are
plain indexes, not foreign keys — the real FKs were added by
``b8c4d9e2f071``). The model-defined ``ix_memories_*`` indexes already
cover these columns, so the legacy stubs are dropped when present.
No-op on databases where they do not exist (e.g. SQLite dev, where the
Task 8 batch table recreation already removed them).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c9e5f0a1b2d3'
down_revision: Union[str, None] = 'b8c4d9e2f071'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_INDEXES = ('fk_memories_human_user_id', 'fk_memories_workspace_id')


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {idx['name'] for idx in inspector.get_indexes('memories')}
    for name in LEGACY_INDEXES:
        if name in existing:
            op.drop_index(name, table_name='memories')


def downgrade() -> None:
    op.create_index('fk_memories_human_user_id', 'memories', ['human_user_id'], unique=False)
    op.create_index('fk_memories_workspace_id', 'memories', ['workspace_id'], unique=False)
