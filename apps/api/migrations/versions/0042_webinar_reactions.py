"""webinar reaction totals

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-23 07:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0042'
down_revision = '0041'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'webinar_reactions',
        sa.Column('webinar_id', sa.String(32), primary_key=True),
        sa.Column('emoji', sa.String(8), primary_key=True),
        sa.Column('count', sa.Integer(), nullable=False, server_default='0'),
    )


def downgrade() -> None:
    op.drop_table('webinar_reactions')
