"""pause and resume cloud recordings

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-23 01:30:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0038'
down_revision = '0037'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('recordings') as b:
        b.add_column(sa.Column('parts', sa.Integer(), nullable=False, server_default='1'))
        b.add_column(sa.Column('paused_at', sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column('paused_s', sa.Float(), nullable=False, server_default='0'))


def downgrade() -> None:
    with op.batch_alter_table('recordings') as b:
        b.drop_column('paused_s')
        b.drop_column('paused_at')
        b.drop_column('parts')
