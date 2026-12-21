"""local recording takes and tracks

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-21 14:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'local_takes',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('studio_id', sa.String(32), sa.ForeignKey('studios.id'), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('started_by', sa.String(32), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_local_takes_studio_id', 'local_takes', ['studio_id'])
    op.create_index('ix_local_takes_workspace_id', 'local_takes', ['workspace_id'])
    op.create_table(
        'local_tracks',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('take_id', sa.String(32), sa.ForeignKey('local_takes.id'), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('identity', sa.String(64), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('received', sa.BigInteger(), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('asset_id', sa.String(32), nullable=True),
        sa.Column('error', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_local_tracks_take_id', 'local_tracks', ['take_id'])
    op.create_index('ix_local_tracks_workspace_id', 'local_tracks', ['workspace_id'])


def downgrade() -> None:
    op.drop_table('local_tracks')
    op.drop_table('local_takes')
