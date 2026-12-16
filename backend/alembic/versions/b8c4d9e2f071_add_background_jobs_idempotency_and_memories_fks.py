"""add background jobs, idempotency keys, and missing memories FKs

Revision ID: b8c4d9e2f071
Revises: 079e3663bea0
Create Date: 2026-12-16

Task 8 (reliability):
- ``background_jobs``: database-backed job queue (Geniffy sync retries).
- ``idempotency_keys``: stored first responses for Idempotency-Key calls.
- Adds the two foreign keys on ``memories`` (``human_user_id`` ->
  ``human_users.user_id``, ``workspace_id`` -> ``workspaces.id``) that
  revision ``2a157f5f83a1`` only added as indexes in the development
  database. This makes ``alembic check`` clean and fresh PostgreSQL
  installs match the SQLAlchemy models.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'b8c4d9e2f071'
down_revision: Union[str, None] = '079e3663bea0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    # Missing FKs from the manually stamped 2a157f5f83a1 migration.
    # batch mode recreates the table on SQLite and is a no-op wrapper
    # (plain ALTER) on PostgreSQL.
    with op.batch_alter_table('memories', schema=None) as batch_op:
        batch_op.create_foreign_key(
            'fk_memories_human_user_id', 'human_users', ['human_user_id'], ['user_id'])
        batch_op.create_foreign_key(
            'fk_memories_workspace_id', 'workspaces', ['workspace_id'], ['id'])

    op.create_table(
        'background_jobs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('job_type', sa.String(length=50), nullable=False),
        sa.Column('dedupe_key', sa.String(length=200), nullable=True),
        sa.Column('payload', JSON_TYPE, nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('max_attempts', sa.Integer(), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('claimed_by', sa.String(length=100), nullable=True),
        sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('lease_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('result', JSON_TYPE, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_background_jobs_job_type'), 'background_jobs', ['job_type'], unique=False)
    op.create_index(op.f('ix_background_jobs_dedupe_key'), 'background_jobs', ['dedupe_key'], unique=True)
    op.create_index(op.f('ix_background_jobs_status'), 'background_jobs', ['status'], unique=False)
    op.create_index(op.f('ix_background_jobs_available_at'), 'background_jobs', ['available_at'], unique=False)
    op.create_index(op.f('ix_background_jobs_lease_expires_at'), 'background_jobs', ['lease_expires_at'], unique=False)

    op.create_table(
        'idempotency_keys',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('scope', sa.String(length=100), nullable=False),
        sa.Column('key', sa.String(length=200), nullable=False),
        sa.Column('actor_id', sa.String(length=200), nullable=False),
        sa.Column('request_hash', sa.String(length=64), nullable=False),
        sa.Column('response_status', sa.Integer(), nullable=False),
        sa.Column('response_body', JSON_TYPE, nullable=False),
        sa.Column('resource_id', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('scope', 'key', 'actor_id', name='uq_idempotency_scope_key_actor'),
    )
    op.create_index(op.f('ix_idempotency_keys_scope'), 'idempotency_keys', ['scope'], unique=False)
    op.create_index(op.f('ix_idempotency_keys_actor_id'), 'idempotency_keys', ['actor_id'], unique=False)
    op.create_index(op.f('ix_idempotency_keys_created_at'), 'idempotency_keys', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_table('idempotency_keys')
    op.drop_table('background_jobs')
    with op.batch_alter_table('memories', schema=None) as batch_op:
        batch_op.drop_constraint('fk_memories_workspace_id', type_='foreignkey')
        batch_op.drop_constraint('fk_memories_human_user_id', type_='foreignkey')
