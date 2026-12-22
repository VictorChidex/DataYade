"""sign-ups wait for their emailed link

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-22 23:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'signup_requests',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('email', sa.String(255), nullable=False),
        sa.Column('name', sa.String(120), nullable=False, server_default=''),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_signup_requests_email', 'signup_requests', ['email'])


def downgrade() -> None:
    op.drop_index('ix_signup_requests_email', 'signup_requests')
    op.drop_table('signup_requests')
