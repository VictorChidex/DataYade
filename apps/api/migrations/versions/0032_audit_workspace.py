"""audit entries know their workspace (for the workspace activity history)

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-22 19:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('audit_log') as b:
        b.add_column(sa.Column('workspace_id', sa.String(32), nullable=True))
        b.create_index('ix_audit_log_workspace_id', ['workspace_id'])


def downgrade() -> None:
    with op.batch_alter_table('audit_log') as b:
        b.drop_index('ix_audit_log_workspace_id')
        b.drop_column('workspace_id')
