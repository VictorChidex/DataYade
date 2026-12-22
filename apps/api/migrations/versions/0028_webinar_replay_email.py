"""webinar replay-ready emails

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-22 15:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinars') as b:
        b.add_column(sa.Column('replay_email', sa.Boolean(), nullable=False, server_default=sa.true()))
        b.add_column(sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table('webinar_registrations') as b:
        b.add_column(sa.Column('replay_sent_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('webinar_registrations') as b:
        b.drop_column('replay_sent_at')
    with op.batch_alter_table('webinars') as b:
        b.drop_column('ended_at')
        b.drop_column('replay_email')
