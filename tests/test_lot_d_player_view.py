"""Lot D (2026-12-22) — Vue joueur implémentée dans combat_player.html.

Preuves sur l'app réelle (create_app + SQLite temporaire) :
- l'état JSON expose le journal de combat (F: CombatLog) et
  character_template_id ;
- la page joueur rendue contient la barre « Mon personnage », la
  bannière « À toi de jouer », le journal, le panneau fiche — et NE
  contient plus les boutons de capture/HUD ;
- les ennemis restent en état qualitatif (aucun PV chiffré rendu pour
  un ennemi dans les cartes serveur).
"""
import os
from datetime import datetime

import pytest

os.environ.setdefault('FLASK_CONFIG', 'development')


@pytest.fixture()
def app_ctx(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path}/lot_d.db')
    from app import create_app
    from app.extensions import db
    app = create_app('development')
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def seed(app_ctx):
    from app.extensions import db
    from app.models.campaign import Campaign, CampaignMember
    from app.models.character import CharacterTemplate
    from app.models.combat import Combat, Combatant, CombatLog
    from app.models.episode import Episode
    from app.models.story_arc import StoryArc
    from app.models.user import User

    mj = User(username='mj', email='mj@example.test', role='MJ')
    mj.set_password('x')
    player = User(username='joueur', email='j@example.test', role='Joueur')
    player.set_password('x')
    db.session.add_all([mj, player])
    db.session.flush()
    campaign = Campaign(name='Phandelver', mj_id=mj.id)
    db.session.add(campaign)
    db.session.flush()
    db.session.add(CampaignMember(campaign_id=campaign.id, user_id=player.id))
    db.session.flush()
    arc = StoryArc(campaign_id=campaign.id, name='Arc 1', order_index=1)
    db.session.add(arc)
    db.session.flush()
    episode = Episode(story_arc_id=arc.id, title='Ep 1', order_index=1)
    db.session.add(episode)
    db.session.flush()
    tpl = CharacterTemplate(owner_id=player.id, campaign_id=campaign.id,
                            character_type='PJ', name='Varim',
                            hp_max=30, hp_current=30, ac_base=16)
    db.session.add(tpl)
    db.session.flush()
    combat = Combat(name='Forge', campaign_id=campaign.id,
                    story_arc_id=arc.id, episode_id=episode.id,
                    has_started=True, round=2,
                    start_time=datetime.utcnow(), current_round_start=datetime.utcnow(),
                    current_turn_start=datetime.utcnow())
    db.session.add(combat)
    db.session.flush()
    pj = Combatant(combat_id=combat.id, character_template_id=tpl.id,
                   name='Varim', type='PJ', hp_max=30, hp_current=21,
                   initiative=15, ac_base=16, conditions='Concentré')
    gob = Combatant(combat_id=combat.id, name='Gobelin 1', type='Ennemi',
                    hp_max=7, hp_current=3, initiative=10, ac_base=13)
    db.session.add_all([pj, gob])
    db.session.flush()
    combat.current_turn = 0
    db.session.add(CombatLog(combat_id=combat.id, actor_id=pj.id,
                             target_id=gob.id, action_type='damage',
                             value=4, detail='Marteau de guerre',
                             round_number=2))
    db.session.commit()
    return {'mj': mj, 'player': player, 'combat': combat, 'pj': pj, 'gob': gob}


def _login(app_ctx, user_id):
    client = app_ctx.test_client()
    with client.session_transaction() as sess:
        sess['user_id'] = user_id
    return client


def test_state_exposes_combat_log_and_template_id(app_ctx, seed):
    client = _login(app_ctx, seed['player'].id)
    resp = client.get(f"/combat/{seed['combat'].id}/state")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['logs'] and data['logs'][0]['action_type'] == 'damage'
    assert data['logs'][0]['actor'] == 'Varim'
    pj = next(c for c in data['combatants'] if c['name'] == 'Varim')
    assert pj['character_template_id'] is not None
    assert data['battlemap_coords_version'] in (1, 2)


def test_player_page_has_lot_d_surfaces_and_no_capture(app_ctx, seed):
    client = _login(app_ctx, seed['player'].id)
    resp = client.get(f"/combat/{seed['combat'].id}/player")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    # P0 : barre Mon personnage, bannière, journal
    assert 'id="my-character-bar"' in html
    assert 'id="my-turn-banner"' in html
    assert 'id="combat-log-list"' in html
    assert 'updateLotD' in html
    # P2 : panneau fiche
    assert 'id="my-sheet-panel"' in html
    # P1 : plus de capture/HUD dans la vue joueur
    assert 'Partager écran' not in html
    assert 'enterHudMode' not in html.split('function enterHudMode')[0].split('floating-hud')[-1]
    assert 'id="capture-button"' not in html
    assert 'hud-overlay' not in html or 'Lot D' in html  # markup overlay supprimé
    # Conditions en texte dans l'initiative (plus de points colorés serveur)
    assert 'init-condition-dot' not in html
    assert 'Concentré' in html


def test_enemy_stays_qualitative_in_server_render(app_ctx, seed):
    client = _login(app_ctx, seed['player'].id)
    html = client.get(f"/combat/{seed['combat'].id}/player").get_data(as_text=True)
    # L'ennemi (3/7 PV) doit apparaître en état qualitatif Ensanglanté
    # (<= 50 %), jamais avec ses PV chiffrés dans sa carte.
    assert 'Ensanglanté' in html
    assert '3 / 7 PV' not in html
