"""audio jobs

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-23 05:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0041'
down_revision = '0040'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'audio_jobs',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('workspace_id', sa.String(32), nullable=False, index=True),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('text', sa.String(3000), nullable=False, server_default=''),
        sa.Column('voice', sa.String(20), nullable=False, server_default=''),
        sa.Column('speed', sa.Float(), nullable=False, server_default='1'),
        sa.Column('source_id', sa.String(32), nullable=False, server_default=''),
        sa.Column('status', sa.String(16), nullable=False, server_default='queued'),
        sa.Column('error', sa.String(300), nullable=False, server_default=''),
        sa.Column('asset_id', sa.String(32), nullable=False, server_default=''),
        sa.Column('engine', sa.String(40), nullable=False, server_default=''),
        sa.Column('seconds', sa.Float(), nullable=False, server_default='0'),
        sa.Column('result_seconds', sa.Float(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('audio_jobs')
