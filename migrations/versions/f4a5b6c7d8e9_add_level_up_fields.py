"""Lot G : niveaux par classe + journal de montee de niveau

Revision ID: f4a5b6c7d8e9
Revises: e3f4a5b6c7d8
Create Date: 2026-12-22
"""
from alembic import op
import sqlalchemy as sa

revision = 'f4a5b6c7d8e9'
down_revision = 'e3f4a5b6c7d8'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('character_template', sa.Column('class_levels_json', sa.Text(), nullable=True))
    op.add_column('character_template', sa.Column('level_history_json', sa.Text(), nullable=True))


def downgrade():
    op.drop_column('character_template', 'level_history_json')
    op.drop_column('character_template', 'class_levels_json')
