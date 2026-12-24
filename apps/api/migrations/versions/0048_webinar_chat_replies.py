"""webinar chat replies

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-24 17:10:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0048'
down_revision = '0047'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinar_chat') as b:
        b.add_column(sa.Column('reply_to', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('webinar_chat') as b:
        b.drop_column('reply_to')
