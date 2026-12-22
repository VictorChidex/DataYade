"""webinar watch time from heartbeats

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-22 13:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinar_registrations') as b:
        b.add_column(sa.Column('live_seconds', sa.Integer(), nullable=False, server_default='0'))
        b.add_column(sa.Column('replay_seconds', sa.Integer(), nullable=False, server_default='0'))
        b.add_column(sa.Column('seen_at', sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column('seen_mode', sa.String(8), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('webinar_registrations') as b:
        for c in ('seen_mode', 'seen_at', 'replay_seconds', 'live_seconds'):
            b.drop_column(c)
