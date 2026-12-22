"""webinar registrants' time zone for emails

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-22 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinar_registrations') as b:
        b.add_column(sa.Column('tz_offset', sa.Integer(), nullable=True))
        b.add_column(sa.Column('tz_label', sa.String(16), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('webinar_registrations') as b:
        b.drop_column('tz_label')
        b.drop_column('tz_offset')
