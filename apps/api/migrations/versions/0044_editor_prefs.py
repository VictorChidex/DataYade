"""editor preferences on the account

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-23 23:45:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0044'
down_revision = '0043'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.add_column(sa.Column('editor_prefs', sa.JSON(), nullable=False, server_default='{}'))


def downgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.drop_column('editor_prefs')
