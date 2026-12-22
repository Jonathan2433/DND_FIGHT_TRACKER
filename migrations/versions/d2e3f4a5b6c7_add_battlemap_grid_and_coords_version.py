"""Lot C : grille battle map (colonnes) + version de coordonnees

Revision ID: d2e3f4a5b6c7
Revises: c1d2e3f4a5b6
Create Date: 2026-12-22
"""
from alembic import op
import sqlalchemy as sa

revision = 'd2e3f4a5b6c7'
down_revision = 'c1d2e3f4a5b6'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('combat', sa.Column('battlemap_grid_cols', sa.Integer(), nullable=True))
    op.add_column('combat', sa.Column('battlemap_coords_version', sa.Integer(), nullable=False, server_default='1'))


def downgrade():
    op.drop_column('combat', 'battlemap_coords_version')
    op.drop_column('combat', 'battlemap_grid_cols')
