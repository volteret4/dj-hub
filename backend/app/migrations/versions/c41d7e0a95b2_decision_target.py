"""decision target

Revision ID: c41d7e0a95b2
Revises: 2818b3120060
Create Date: 2026-12-31 04:20:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'c41d7e0a95b2'
down_revision = '2818b3120060'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('decisions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('target', sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table('decisions', schema=None) as batch_op:
        batch_op.drop_column('target')
