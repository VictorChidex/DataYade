"""workspace setting: delete studio recordings after N days (0 = keep them)

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-21 12:10:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('workspaces') as b:
        b.add_column(sa.Column('recording_retention_days', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    with op.batch_alter_table('workspaces') as b:
        b.drop_column('recording_retention_days')
