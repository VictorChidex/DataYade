"""webinar waiting list

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-22 16:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinar_registrations') as b:
        b.add_column(sa.Column('waitlisted', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('webinar_registrations') as b:
        b.drop_column('waitlisted')
