"""studio rundowns

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-23 00:30:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0037'
down_revision = '0036'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('studios') as b:
        b.add_column(sa.Column('rundown', sa.JSON(), nullable=False, server_default='{}'))


def downgrade() -> None:
    with op.batch_alter_table('studios') as b:
        b.drop_column('rundown')
