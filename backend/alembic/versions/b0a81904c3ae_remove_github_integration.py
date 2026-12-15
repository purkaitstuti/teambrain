"""remove github integration tables

Revision ID: b0a81904c3ae
Revises: d8fc6dfa33f1
Create Date: 2026-12-15

Permanently removes the GitHub integration schema (installations,
repositories, issues, pull requests). Downgrade recreates the tables
exactly as created by migrations c63b6ccf860d and d8fc6dfa33f1.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'b0a81904c3ae'
down_revision: Union[str, None] = 'd8fc6dfa33f1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index(op.f('ix_github_pull_requests_state'), table_name='github_pull_requests')
    op.drop_index(op.f('ix_github_pull_requests_repository_id'), table_name='github_pull_requests')
    op.drop_index(op.f('ix_github_pull_requests_github_pull_request_id'), table_name='github_pull_requests')
    op.drop_table('github_pull_requests')
    op.drop_index(op.f('ix_github_issues_state'), table_name='github_issues')
    op.drop_index(op.f('ix_github_issues_repository_id'), table_name='github_issues')
    op.drop_index(op.f('ix_github_issues_github_issue_id'), table_name='github_issues')
    op.drop_table('github_issues')
    op.drop_index(op.f('ix_github_repositories_selected'), table_name='github_repositories')
    op.drop_index(op.f('ix_github_repositories_installation_id'), table_name='github_repositories')
    op.drop_index(op.f('ix_github_repositories_github_repository_id'), table_name='github_repositories')
    op.drop_index(op.f('ix_github_repositories_full_name'), table_name='github_repositories')
    op.drop_table('github_repositories')
    op.drop_index(op.f('ix_github_installations_installation_id'), table_name='github_installations')
    op.drop_table('github_installations')


def downgrade() -> None:
    op.create_table('github_installations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('installation_id', sa.Integer(), nullable=False),
    sa.Column('account_login', sa.String(length=255), nullable=True),
    sa.Column('account_type', sa.String(length=50), nullable=True),
    sa.Column('html_url', sa.String(length=500), nullable=True),
    sa.Column('suspended', sa.Boolean(), nullable=False),
    sa.Column('disconnected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_checked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_github_installations_installation_id'), 'github_installations', ['installation_id'], unique=True)
    op.create_table('github_repositories',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('github_repository_id', sa.Integer(), nullable=False),
    sa.Column('installation_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('full_name', sa.String(length=500), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('private', sa.Boolean(), nullable=False),
    sa.Column('default_branch', sa.String(length=255), nullable=True),
    sa.Column('html_url', sa.String(length=500), nullable=True),
    sa.Column('owner_login', sa.String(length=255), nullable=True),
    sa.Column('selected', sa.Boolean(), nullable=False),
    sa.Column('accessible', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['installation_id'], ['github_installations.installation_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_github_repositories_full_name'), 'github_repositories', ['full_name'], unique=False)
    op.create_index(op.f('ix_github_repositories_github_repository_id'), 'github_repositories', ['github_repository_id'], unique=True)
    op.create_index(op.f('ix_github_repositories_installation_id'), 'github_repositories', ['installation_id'], unique=False)
    op.create_index(op.f('ix_github_repositories_selected'), 'github_repositories', ['selected'], unique=False)
    op.create_table('github_issues',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('github_issue_id', sa.Integer(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('repository_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=1000), nullable=False),
    sa.Column('body', sa.Text(), nullable=True),
    sa.Column('state', sa.String(length=20), nullable=False),
    sa.Column('html_url', sa.String(length=500), nullable=True),
    sa.Column('author_login', sa.String(length=255), nullable=True),
    sa.Column('labels', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('comments_count', sa.Integer(), nullable=False),
    sa.Column('github_created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('github_updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('github_closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['repository_id'], ['github_repositories.github_repository_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_github_issues_github_issue_id'), 'github_issues', ['github_issue_id'], unique=True)
    op.create_index(op.f('ix_github_issues_repository_id'), 'github_issues', ['repository_id'], unique=False)
    op.create_index(op.f('ix_github_issues_state'), 'github_issues', ['state'], unique=False)
    op.create_table('github_pull_requests',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('github_pull_request_id', sa.Integer(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('repository_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=1000), nullable=False),
    sa.Column('body', sa.Text(), nullable=True),
    sa.Column('state', sa.String(length=20), nullable=False),
    sa.Column('html_url', sa.String(length=500), nullable=True),
    sa.Column('author_login', sa.String(length=255), nullable=True),
    sa.Column('labels', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('head_branch', sa.String(length=500), nullable=True),
    sa.Column('base_branch', sa.String(length=500), nullable=True),
    sa.Column('draft', sa.Boolean(), nullable=False),
    sa.Column('comments_count', sa.Integer(), nullable=False),
    sa.Column('github_created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('github_updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('github_closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('github_merged_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['repository_id'], ['github_repositories.github_repository_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_github_pull_requests_github_pull_request_id'), 'github_pull_requests', ['github_pull_request_id'], unique=True)
    op.create_index(op.f('ix_github_pull_requests_repository_id'), 'github_pull_requests', ['repository_id'], unique=False)
    op.create_index(op.f('ix_github_pull_requests_state'), 'github_pull_requests', ['state'], unique=False)
