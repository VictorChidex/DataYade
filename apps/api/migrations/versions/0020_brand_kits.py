"""workspace brand kits

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-21 13:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('workspaces') as b:
        b.add_column(sa.Column('brand_kits', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    with op.batch_alter_table('workspaces') as b:
        b.drop_column('brand_kits')
