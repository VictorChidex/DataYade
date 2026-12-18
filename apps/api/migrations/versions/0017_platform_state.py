"""spending guard: platform-wide switches (emergency stop, spending limit)

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-18 10:20:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('platform_state',
                    sa.Column('key', sa.String(length=32), nullable=False),
                    sa.Column('value', sa.JSON(), nullable=False),
                    sa.Column('updated_by', sa.String(length=32), nullable=True),
                    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
                    sa.PrimaryKeyConstraint('key'))


def downgrade() -> None:
    op.drop_table('platform_state')
