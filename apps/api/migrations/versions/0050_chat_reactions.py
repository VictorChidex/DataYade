"""emoji reactions on webinar chat messages

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-24 19:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0050'
down_revision = '0049'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinar_chat') as b:
        b.add_column(sa.Column('reactions', sa.JSON(), nullable=False, server_default='{}'))


def downgrade() -> None:
    with op.batch_alter_table('webinar_chat') as b:
        b.drop_column('reactions')
