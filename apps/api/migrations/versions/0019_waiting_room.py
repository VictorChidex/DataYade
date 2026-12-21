"""studio waiting room and co-host links

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-21 12:40:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('studios') as b:
        b.add_column(sa.Column('waiting_room', sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table('studio_invites') as b:
        b.add_column(sa.Column('cohost', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table('studio_requests',
                    sa.Column('id', sa.String(length=32), nullable=False),
                    sa.Column('studio_id', sa.String(length=32), sa.ForeignKey('studios.id'), nullable=False),
                    sa.Column('invite_id', sa.String(length=32), nullable=False),
                    sa.Column('name', sa.String(length=60), nullable=False),
                    sa.Column('poll_hash', sa.String(length=64), nullable=False),
                    sa.Column('status', sa.String(length=12), nullable=False),
                    sa.Column('identity', sa.String(length=40), nullable=False),
                    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
                    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
                    sa.PrimaryKeyConstraint('id'))
    op.create_index('ix_studio_requests_studio_id', 'studio_requests', ['studio_id'])


def downgrade() -> None:
    op.drop_index('ix_studio_requests_studio_id', 'studio_requests')
    op.drop_table('studio_requests')
    with op.batch_alter_table('studio_invites') as b:
        b.drop_column('cohost')
    with op.batch_alter_table('studios') as b:
        b.drop_column('waiting_room')
