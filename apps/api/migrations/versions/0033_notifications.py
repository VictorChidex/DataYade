"""in-app notifications

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-22 20:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('notifications',
                    sa.Column('id', sa.String(32), primary_key=True),
                    sa.Column('user_id', sa.String(32), nullable=False),
                    sa.Column('workspace_id', sa.String(32), nullable=False),
                    sa.Column('kind', sa.String(32), nullable=False),
                    sa.Column('text', sa.String(300), nullable=False),
                    sa.Column('link', sa.String(200), nullable=False, server_default=''),
                    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
                    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_notifications_user_id', 'notifications', ['user_id'])
    op.create_index('ix_notifications_workspace_id', 'notifications', ['workspace_id'])
    op.create_index('ix_notifications_created_at', 'notifications', ['created_at'])


def downgrade() -> None:
    op.drop_table('notifications')
