"""broadcast auto-reconnect: remember the quality and count restarts

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-18 06:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('broadcasts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('quality', sa.String(length=16), nullable=False, server_default='720p'))
        batch_op.add_column(sa.Column('restarts', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    with op.batch_alter_table('broadcasts', schema=None) as batch_op:
        batch_op.drop_column('restarts')
        batch_op.drop_column('quality')
