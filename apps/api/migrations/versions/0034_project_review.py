"""approval stage for projects

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-22 21:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None

COLS = ('review_status', 'review_note', 'review_requested_by', 'reviewed_by', 'review_revision', 'review_at')


def upgrade() -> None:
    with op.batch_alter_table('projects') as b:
        b.add_column(sa.Column('review_status', sa.String(16), nullable=False, server_default=''))
        b.add_column(sa.Column('review_note', sa.String(300), nullable=False, server_default=''))
        b.add_column(sa.Column('review_requested_by', sa.String(32), nullable=False, server_default=''))
        b.add_column(sa.Column('reviewed_by', sa.String(32), nullable=False, server_default=''))
        b.add_column(sa.Column('review_revision', sa.Integer(), nullable=True))
        b.add_column(sa.Column('review_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('projects') as b:
        for c in COLS:
            b.drop_column(c)
