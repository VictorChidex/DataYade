"""webinar reminder emails

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-22 11:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinars') as b:
        b.add_column(sa.Column('reminders', sa.Boolean(), nullable=False, server_default=sa.true()))
    with op.batch_alter_table('webinar_registrations') as b:
        b.add_column(sa.Column('token_sealed', sa.String(400), nullable=False, server_default=''))
        b.add_column(sa.Column('reminded_day_at', sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column('reminded_soon_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('webinar_registrations') as b:
        b.drop_column('reminded_soon_at')
        b.drop_column('reminded_day_at')
        b.drop_column('token_sealed')
    with op.batch_alter_table('webinars') as b:
        b.drop_column('reminders')
