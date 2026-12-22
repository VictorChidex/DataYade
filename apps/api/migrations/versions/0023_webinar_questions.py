"""webinar audience questions

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-22 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'webinar_questions',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('webinar_id', sa.String(32), sa.ForeignKey('webinars.id'), nullable=False),
        sa.Column('registration_id', sa.String(32), nullable=False),
        sa.Column('text', sa.String(500), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('votes', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_webinar_questions_webinar_id', 'webinar_questions', ['webinar_id'])
    op.create_index('ix_webinar_questions_registration_id', 'webinar_questions', ['registration_id'])


def downgrade() -> None:
    op.drop_table('webinar_questions')
