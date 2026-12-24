"""workspaces that need a project approved before it is exported

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-24 18:20:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0049'
down_revision = '0048'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('workspaces') as b:
        b.add_column(sa.Column('require_approval', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('workspaces') as b:
        b.drop_column('require_approval')
