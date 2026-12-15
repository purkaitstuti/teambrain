"""add memory relationships, consolidations and lifecycle labels

Revision ID: e7b3c91d5a46
Revises: d5a7c19e4b82
Create Date: 2026-12-15

Creates ``memory_relationships`` and ``consolidations`` tables and adds
``lifecycle_status`` / ``superseded_by_id`` columns to ``memories``
(default ``current``). Existing memories, agents, tasks and history are
untouched; original records are never deleted by this migration.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'e7b3c91d5a46'
down_revision: Union[str, None] = 'd5a7c19e4b82'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('memories', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lifecycle_status', sa.String(length=30), server_default='current', nullable=False))
        batch_op.add_column(sa.Column('superseded_by_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_memories_superseded_by_id', 'memories', ['superseded_by_id'], ['id'])
    op.create_index(op.f('ix_memories_lifecycle_status'), 'memories', ['lifecycle_status'], unique=False)
    op.create_index(op.f('ix_memories_superseded_by_id'), 'memories', ['superseded_by_id'], unique=False)

    op.create_table('memory_relationships',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('source_memory_id', sa.Integer(), nullable=False),
    sa.Column('target_memory_id', sa.Integer(), nullable=False),
    sa.Column('relationship_type', sa.String(length=30), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('review_status', sa.String(length=20), nullable=False),
    sa.Column('needs_review', sa.Boolean(), nullable=False),
    sa.Column('actor_agent_id', sa.String(length=100), nullable=True),
    sa.Column('actor_kind', sa.String(length=20), nullable=False),
    sa.Column('actor_label', sa.String(length=200), nullable=True),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.Column('evidence', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('reviewed_by', sa.String(length=200), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('review_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['actor_agent_id'], ['agents.agent_id'], ),
    sa.ForeignKeyConstraint(['source_memory_id'], ['memories.id'], ),
    sa.ForeignKeyConstraint(['target_memory_id'], ['memories.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source_memory_id', 'target_memory_id', 'relationship_type', name='uq_memory_relationship')
    )
    op.create_index(op.f('ix_memory_relationships_source_memory_id'), 'memory_relationships', ['source_memory_id'], unique=False)
    op.create_index(op.f('ix_memory_relationships_target_memory_id'), 'memory_relationships', ['target_memory_id'], unique=False)
    op.create_index(op.f('ix_memory_relationships_relationship_type'), 'memory_relationships', ['relationship_type'], unique=False)
    op.create_index(op.f('ix_memory_relationships_status'), 'memory_relationships', ['status'], unique=False)
    op.create_index(op.f('ix_memory_relationships_review_status'), 'memory_relationships', ['review_status'], unique=False)
    op.create_index(op.f('ix_memory_relationships_actor_agent_id'), 'memory_relationships', ['actor_agent_id'], unique=False)

    op.create_table('consolidations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=500), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('needs_review', sa.Boolean(), nullable=False),
    sa.Column('source_memory_ids', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('source_snapshot', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('dedupe_key', sa.String(length=64), nullable=False),
    sa.Column('actor_agent_id', sa.String(length=100), nullable=True),
    sa.Column('actor_kind', sa.String(length=20), nullable=False),
    sa.Column('actor_label', sa.String(length=200), nullable=True),
    sa.Column('reviewed_by', sa.String(length=200), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('review_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['actor_agent_id'], ['agents.agent_id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_consolidations_status'), 'consolidations', ['status'], unique=False)
    op.create_index(op.f('ix_consolidations_dedupe_key'), 'consolidations', ['dedupe_key'], unique=True)
    op.create_index(op.f('ix_consolidations_actor_agent_id'), 'consolidations', ['actor_agent_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_consolidations_actor_agent_id'), table_name='consolidations')
    op.drop_index(op.f('ix_consolidations_dedupe_key'), table_name='consolidations')
    op.drop_index(op.f('ix_consolidations_status'), table_name='consolidations')
    op.drop_table('consolidations')
    op.drop_index(op.f('ix_memory_relationships_actor_agent_id'), table_name='memory_relationships')
    op.drop_index(op.f('ix_memory_relationships_review_status'), table_name='memory_relationships')
    op.drop_index(op.f('ix_memory_relationships_status'), table_name='memory_relationships')
    op.drop_index(op.f('ix_memory_relationships_relationship_type'), table_name='memory_relationships')
    op.drop_index(op.f('ix_memory_relationships_target_memory_id'), table_name='memory_relationships')
    op.drop_index(op.f('ix_memory_relationships_source_memory_id'), table_name='memory_relationships')
    op.drop_table('memory_relationships')
    op.drop_index(op.f('ix_memories_superseded_by_id'), table_name='memories')
    op.drop_index(op.f('ix_memories_lifecycle_status'), table_name='memories')
    with op.batch_alter_table('memories', schema=None) as batch_op:
        batch_op.drop_constraint('fk_memories_superseded_by_id', type_='foreignkey')
        batch_op.drop_column('superseded_by_id')
        batch_op.drop_column('lifecycle_status')
