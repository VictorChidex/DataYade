"""words the host blocks in a webinar chat

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-24 16:40:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0047'
down_revision = '0046'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinars') as b:
        b.add_column(sa.Column('chat_words', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    with op.batch_alter_table('webinars') as b:
        b.drop_column('chat_words')
