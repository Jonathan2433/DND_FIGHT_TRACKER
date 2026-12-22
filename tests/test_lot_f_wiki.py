"""Lot F (2026-12-22) — Wiki second cerveau.

F1 champs prévu/avéré/fils ; F2 @-mentions + backlinks ; F3 secret MJ
et pin masqué jamais exposés aux joueurs ; F4 propositions depuis un
résumé, écriture seulement après validation MJ (ajout, pas écrasement).
"""
import pytest
from flask import Flask

import app.models  # noqa: F401
from app.application.use_cases.wiki_service import WikiService
from app.extensions import db
from app.models.campaign import Campaign
from app.models.character import CharacterTemplate
from app.models.user import User
from app.models.wiki import WikiEntity, WikiUpdateProposal


@pytest.fixture()
def app_ctx(tmp_path):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/lot_f.db',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def seed(app_ctx):
    mj = User(username='mj', email='mj@example.test', role='MJ')
    mj.set_password('x')
    db.session.add(mj)
    db.session.flush()
    campaign = Campaign(name='Phandelver', mj_id=mj.id)
    db.session.add(campaign)
    db.session.flush()
    pj = CharacterTemplate(owner_id=mj.id, campaign_id=campaign.id,
                           character_type='PJ', name='Varim',
                           hp_max=30, hp_current=30, ac_base=16,
                           wiki_prevu='Clerc de Moradin.')
    lieu = WikiEntity(campaign_id=campaign.id, entity_type='lieu',
                      name='Forge des Sorts',
                      wiki_prevu='La bille de verre est la clé, cf. @Varim.',
                      mj_secret='Nezznar y attend le groupe.',
                      map_label='Mine', map_pin_x=42.0, map_pin_y=55.0,
                      pin_visible_players=False)
    db.session.add_all([pj, lieu])
    db.session.commit()
    return {'mj': mj, 'campaign': campaign, 'pj': pj, 'lieu': lieu}


def test_f1_fields_roundtrip(seed):
    lieu = WikiEntity.query.get(seed['lieu'].id)
    assert lieu.wiki_prevu.startswith('La bille')
    pj = CharacterTemplate.query.get(seed['pj'].id)
    assert pj.wiki_prevu == 'Clerc de Moradin.'
    assert pj.pin_visible_players is True  # défaut


def test_f2_mentions_and_backlinks(seed):
    cid = seed['campaign'].id
    resolved = WikiService.resolve_mentions(cid, 'cf. @Varim et @Forge des Sorts.')
    names = {r['name'] for r in resolved}
    assert names == {'Varim', 'Forge des Sorts'}
    assert all(r['url'].startswith(f'/wiki/campaign/{cid}/entity/') for r in resolved)
    backlinks = WikiService.backlinks(cid, 'Varim')
    assert [b['name'] for b in backlinks] == ['Forge des Sorts']


def test_f3_secret_and_hidden_pin_never_leak_to_players(seed):
    lieu = WikiEntity.query.get(seed['lieu'].id)
    player_view = WikiService.public_view(lieu, is_mj=False)
    assert 'mj_secret' not in player_view
    assert player_view['pin'] is None  # pin masqué par le MJ
    mj_view = WikiService.public_view(lieu, is_mj=True)
    assert mj_view['mj_secret'] == 'Nezznar y attend le groupe.'
    assert mj_view['pin']['x'] == 42.0


def test_f4_proposal_requires_mj_validation_and_appends(seed):
    cid = seed['campaign'].id
    summary = "Le groupe atteint la Forge des Sorts. Varim rallume la forge."
    proposals = WikiService.propose_updates_from_summary(cid, summary)
    assert len(proposals) == 2
    assert all(p.status == 'pending' for p in proposals)
    # Rien n'est encore écrit sur les fiches
    assert WikiEntity.query.get(seed['lieu'].id).wiki_avere is None

    lieu_proposal = next(p for p in proposals if p.entity_kind == 'wiki')
    WikiService.decide_proposal(lieu_proposal.id, accept=True,
                                decided_by_user_id=seed['mj'].id)
    lieu = WikiEntity.query.get(seed['lieu'].id)
    assert 'atteint la Forge des Sorts' in (lieu.wiki_avere or '')
    assert WikiUpdateProposal.query.get(lieu_proposal.id).status == 'accepted'

    pj_proposal = next(p for p in proposals if p.entity_kind == 'character')
    WikiService.decide_proposal(pj_proposal.id, accept=False,
                                decided_by_user_id=seed['mj'].id)
    assert CharacterTemplate.query.get(seed['pj'].id).wiki_avere is None
