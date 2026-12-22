"""webinar polls

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-22 14:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'webinar_polls',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('webinar_id', sa.String(32), sa.ForeignKey('webinars.id'), nullable=False),
        sa.Column('question', sa.String(200), nullable=False),
        sa.Column('options', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(8), nullable=False, server_default='draft'),
        sa.Column('votes', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_webinar_polls_webinar_id', 'webinar_polls', ['webinar_id'])


def downgrade() -> None:
    op.drop_index('ix_webinar_polls_webinar_id', 'webinar_polls')
    op.drop_table('webinar_polls')
