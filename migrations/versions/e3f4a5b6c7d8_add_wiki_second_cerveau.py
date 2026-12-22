"""Lot F : wiki second cerveau (entites, champs prevu/avere/fils, propositions)

Revision ID: e3f4a5b6c7d8
Revises: d2e3f4a5b6c7
Create Date: 2026-12-22
"""
from alembic import op
import sqlalchemy as sa

revision = 'e3f4a5b6c7d8'
down_revision = 'd2e3f4a5b6c7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'wiki_entity',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('campaign_id', sa.Integer(), sa.ForeignKey('campaign.id'), nullable=False),
        sa.Column('entity_type', sa.String(20), nullable=False),
        sa.Column('name', sa.String(150), nullable=False),
        sa.Column('description', sa.Text()),
        sa.Column('wiki_prevu', sa.Text()),
        sa.Column('wiki_avere', sa.Text()),
        sa.Column('wiki_fils_ouverts', sa.Text()),
        sa.Column('mj_secret', sa.Text()),
        sa.Column('map_label', sa.String(150)),
        sa.Column('map_pin_x', sa.Float()),
        sa.Column('map_pin_y', sa.Float()),
        sa.Column('pin_visible_players', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_by_user_id', sa.Integer(), sa.ForeignKey('user.id')),
        sa.Column('created_at', sa.DateTime()),
        sa.Column('updated_at', sa.DateTime()),
    )
    op.create_index('ix_wiki_entity_campaign_id', 'wiki_entity', ['campaign_id'])
    op.create_table(
        'wiki_update_proposal',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('campaign_id', sa.Integer(), sa.ForeignKey('campaign.id'), nullable=False),
        sa.Column('episode_id', sa.Integer(), sa.ForeignKey('episode.id')),
        sa.Column('entity_kind', sa.String(20), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=False),
        sa.Column('field', sa.String(30), nullable=False, server_default='wiki_avere'),
        sa.Column('proposed_text', sa.Text(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('created_by_user_id', sa.Integer(), sa.ForeignKey('user.id')),
        sa.Column('decided_by_user_id', sa.Integer(), sa.ForeignKey('user.id')),
        sa.Column('created_at', sa.DateTime()),
        sa.Column('decided_at', sa.DateTime()),
    )
    op.create_index('ix_wiki_update_proposal_campaign_id', 'wiki_update_proposal', ['campaign_id'])
    for col, typ in (('wiki_prevu', sa.Text()), ('wiki_avere', sa.Text()),
                     ('wiki_fils_ouverts', sa.Text()), ('wiki_mj_secret', sa.Text()),
                     ('map_label', sa.String(150)), ('map_pin_x', sa.Float()),
                     ('map_pin_y', sa.Float())):
        op.add_column('character_template', sa.Column(col, typ, nullable=True))
    op.add_column('character_template', sa.Column('pin_visible_players', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    op.drop_column('character_template', 'pin_visible_players')
    for col in ('map_pin_y', 'map_pin_x', 'map_label', 'wiki_mj_secret',
                'wiki_fils_ouverts', 'wiki_avere', 'wiki_prevu'):
        op.drop_column('character_template', col)
    op.drop_index('ix_wiki_update_proposal_campaign_id', table_name='wiki_update_proposal')
    op.drop_table('wiki_update_proposal')
    op.drop_index('ix_wiki_entity_campaign_id', table_name='wiki_entity')
    op.drop_table('wiki_entity')
