"""font library

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-23 09:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0043'
down_revision = '0042'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'font_families',
        sa.Column('id', sa.String(80), primary_key=True),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=True),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('designer', sa.String(300), nullable=False, server_default=''),
        sa.Column('category', sa.String(20), nullable=False, server_default=''),
        sa.Column('classes', sa.JSON(), nullable=False),
        sa.Column('classes_text', sa.String(4000), nullable=False, server_default=''),
        sa.Column('tags', sa.JSON(), nullable=False),
        sa.Column('subsets', sa.JSON(), nullable=False),
        sa.Column('styles', sa.JSON(), nullable=False),
        sa.Column('axes', sa.JSON(), nullable=False),
        sa.Column('variable', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('license', sa.String(40), nullable=False),
        sa.Column('commercial', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('attribution', sa.String(1000), nullable=False, server_default=''),
        sa.Column('source_url', sa.String(300), nullable=False, server_default=''),
        sa.Column('dir', sa.String(160), nullable=False, server_default=''),
        sa.Column('date_added', sa.String(10), nullable=False, server_default=''),
        sa.Column('search', sa.String(4000), nullable=False, server_default=''),
        sa.Column('installed_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_font_families_name', 'font_families', ['name'])
    op.create_index('ix_font_families_workspace_id', 'font_families', ['workspace_id'])
    op.create_table(
        'font_favorites',
        sa.Column('user_id', sa.String(32), primary_key=True),
        sa.Column('family_id', sa.String(80), primary_key=True),
    )
    op.create_table(
        'font_uses',
        sa.Column('user_id', sa.String(32), primary_key=True),
        sa.Column('family_id', sa.String(80), primary_key=True),
        sa.Column('count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('font_uses')
    op.drop_table('font_favorites')
    op.drop_index('ix_font_families_workspace_id', 'font_families')
    op.drop_index('ix_font_families_name', 'font_families')
    op.drop_table('font_families')
