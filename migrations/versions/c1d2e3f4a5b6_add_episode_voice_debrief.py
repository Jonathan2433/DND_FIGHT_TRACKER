"""Ajoute la table episode_voice_debrief (debrief vocal post-session).

Revision ID: c1d2e3f4a5b6
Revises: f0a1b2c3d4e5
"""
from alembic import op
import sqlalchemy as sa

revision = 'c1d2e3f4a5b6'
down_revision = 'f0a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'episode_voice_debrief',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('episode_id', sa.Integer(), nullable=False),
        sa.Column('created_by_user_id', sa.Integer(), nullable=False),
        sa.Column('audio_filename', sa.String(length=255), nullable=True),
        sa.Column('audio_deleted_at', sa.DateTime(), nullable=True),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='pending'),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('transcript', sa.Text(), nullable=True),
        sa.Column('draft_summary', sa.Text(), nullable=True),
        sa.Column('combat_section', sa.Text(), nullable=True),
        sa.Column('stt_model_name', sa.String(length=120), nullable=True),
        sa.Column('llm_model_name', sa.String(length=120), nullable=True),
        sa.Column('saved_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['user.id']),
        sa.ForeignKeyConstraint(['episode_id'], ['episode.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_episode_voice_debrief_episode_id', 'episode_voice_debrief', ['episode_id'])


def downgrade():
    op.drop_index('ix_episode_voice_debrief_episode_id', table_name='episode_voice_debrief')
    op.drop_table('episode_voice_debrief')
