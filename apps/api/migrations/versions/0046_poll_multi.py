"""webinar polls that allow more than one answer

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-24 16:10:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0046'
down_revision = '0045'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinar_polls') as b:
        b.add_column(sa.Column('multi', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('webinar_polls') as b:
        b.drop_column('multi')
