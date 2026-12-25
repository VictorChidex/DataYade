"""quiz polls: the right answers of a webinar poll

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-24 20:30:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0052'
down_revision = '0051'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('webinar_polls') as b:
        b.add_column(sa.Column('correct', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    with op.batch_alter_table('webinar_polls') as b:
        b.drop_column('correct')
