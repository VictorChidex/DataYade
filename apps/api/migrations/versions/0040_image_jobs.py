"""image jobs

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-23 04:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'image_jobs',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('workspace_id', sa.String(32), nullable=False, index=True),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('prompt', sa.String(500), nullable=False),
        sa.Column('negative', sa.String(300), nullable=False, server_default=''),
        sa.Column('width', sa.Integer(), nullable=False, server_default='512'),
        sa.Column('height', sa.Integer(), nullable=False, server_default='512'),
        sa.Column('steps', sa.Integer(), nullable=False, server_default='25'),
        sa.Column('seed', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('status', sa.String(16), nullable=False, server_default='queued'),
        sa.Column('error', sa.String(300), nullable=False, server_default=''),
        sa.Column('asset_id', sa.String(32), nullable=False, server_default=''),
        sa.Column('engine', sa.String(80), nullable=False, server_default=''),
        sa.Column('seconds', sa.Float(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('image_jobs')
