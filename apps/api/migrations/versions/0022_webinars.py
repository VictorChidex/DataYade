"""webinars and registrations

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-21 16:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'webinars',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('workspace_id', sa.String(32), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('studio_id', sa.String(32), sa.ForeignKey('studios.id'), nullable=False),
        sa.Column('slug', sa.String(24), nullable=False, unique=True),
        sa.Column('title', sa.String(140), nullable=False),
        sa.Column('description', sa.String(2000), nullable=False),
        sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('duration_minutes', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('registration_open', sa.Boolean(), nullable=False),
        sa.Column('max_attendees', sa.Integer(), nullable=False),
        sa.Column('replay_asset_id', sa.String(32), nullable=True),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_webinars_workspace_id', 'webinars', ['workspace_id'])
    op.create_index('ix_webinars_studio_id', 'webinars', ['studio_id'])
    op.create_table(
        'webinar_registrations',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('webinar_id', sa.String(32), sa.ForeignKey('webinars.id'), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('email', sa.String(254), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('watched_live_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('watched_replay_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('webinar_id', 'email'),
    )
    op.create_index('ix_webinar_registrations_webinar_id', 'webinar_registrations', ['webinar_id'])
    op.create_index('ix_webinar_registrations_token_hash', 'webinar_registrations', ['token_hash'])


def downgrade() -> None:
    op.drop_table('webinar_registrations')
    op.drop_table('webinars')
