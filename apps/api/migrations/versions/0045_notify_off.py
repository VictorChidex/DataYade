"""kinds of notification a person turned off

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-24 13:40:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0045'
down_revision = '0044'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.add_column(sa.Column('notify_off', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.drop_column('notify_off')
