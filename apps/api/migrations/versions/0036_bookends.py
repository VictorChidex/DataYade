"""workspace intro and outro clips

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-22 23:30:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0036'
down_revision = '0035'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('workspaces') as b:
        b.add_column(sa.Column('bookends', sa.JSON(), nullable=False, server_default='{}'))


def downgrade() -> None:
    with op.batch_alter_table('workspaces') as b:
        b.drop_column('bookends')
