"""webinar chat

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-22 17:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'webinar_chat',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('webinar_id', sa.String(32), sa.ForeignKey('webinars.id'), nullable=False),
        sa.Column('registration_id', sa.String(32), nullable=False, server_default=''),
        sa.Column('user_id', sa.String(32), nullable=False, server_default=''),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('text', sa.String(300), nullable=False),
        sa.Column('hidden', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_webinar_chat_webinar_id', 'webinar_chat', ['webinar_id'])
    op.create_index('ix_webinar_chat_registration_id', 'webinar_chat', ['registration_id'])


def downgrade() -> None:
    op.drop_index('ix_webinar_chat_registration_id', 'webinar_chat')
    op.drop_index('ix_webinar_chat_webinar_id', 'webinar_chat')
    op.drop_table('webinar_chat')
