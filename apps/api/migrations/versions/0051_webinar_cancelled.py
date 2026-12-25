"""how many people cancelled a webinar registration

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-24 20:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0051'
down_revision = '0050'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinars') as b:
        b.add_column(sa.Column('cancelled', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    with op.batch_alter_table('webinars') as b:
        b.drop_column('cancelled')
