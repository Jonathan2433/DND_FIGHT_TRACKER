"""Lot A (2026-12-22) — Fiabilité session.

A1 : réinscription dans la room Socket.IO à chaque (re)connexion.
A4 : indicateur de fraîcheur de synchro.

Preuves :
- statiques : combat_sync.js contient le handler 'connect' qui réémet
  join_combat, les deux templates le chargent et l'initialisent, et ne
  réémettent plus join_combat « à la main » au chargement ;
- serveur : un client Socket.IO qui se connecte, rejoint la room, se
  déconnecte puis se REconnecte (nouvelle session) et rejoint à nouveau
  reçoit bien les broadcasts de la room après reconnexion — c'est le
  scénario exact du redémarrage du 2026-12-21 à 19 h.
"""
import re
from pathlib import Path

import pytest
from flask import Flask

import app.models  # noqa: F401
from app.extensions import db, socketio
from app.web.sockets import register_all_socketio_events

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


# ---------------- A1/A4 : preuves statiques côté client ----------------

def test_combat_sync_rejoins_room_on_every_connect():
    js = _read('static/js/combat_sync.js')
    assert "socket.on('connect'" in js
    # dans le handler connect, join_combat est réémis
    connect_block = js.split("socket.on('connect'")[1].split("socket.on('disconnect'")[0]
    assert 'joinRoom()' in connect_block
    assert "socket.emit('join_combat', { combat_id: combatId })" in js


def test_combat_sync_has_freshness_indicator_states():
    js = _read('static/js/combat_sync.js')
    for label in ('En direct', 'Reconnexion', 'Synchro : il y a'):
        assert label in js
    assert 'sync_ack' in js
    assert 'data-sync-indicator' in js or 'combat-sync-indicator' in js


@pytest.mark.parametrize('template', ['templates/combat.html', 'templates/combat_player.html'])
def test_templates_use_combat_sync_and_no_manual_join(template):
    html = _read(template)
    assert 'js/combat_sync.js' in html
    assert 'CombatSync.init(socket, combatId)' in html
    # plus aucun join émis manuellement au chargement (double inscription
    # initiale + zéro réinscription à la reconnexion = ancien bug)
    assert "socket.emit('join_combat'" not in html


def test_player_token_move_uses_socket_diff_with_http_fallback():
    html = _read('templates/combat_player.html')
    assert "socket.emit('battlemap_token_moved'" in html
    assert 'savePlayerTokenPosition(tokenId, x, y, 2)' in html  # repli conservé (lot C : % image)


# ---------------- A1 : preuve serveur (reconnexion = nouvelle session) --

@pytest.fixture()
def sio_app(tmp_path):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY='lot-a-test',
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/lot_a.db',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    socketio.init_app(app, async_mode='threading')
    register_all_socketio_events(socketio)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def _join_and_collect(client, combat_id):
    client.emit('join_combat', {'combat_id': combat_id})
    received = client.get_received()
    acks = [r for r in received if r['name'] == 'sync_ack']
    assert acks and acks[0]['args'][0]['combat_id'] == combat_id
    return received


def test_reconnect_rejoin_room_receives_broadcasts(sio_app):
    combat_id = 4242
    # Session 1 : connexion + join + broadcast reçu.
    client1 = socketio.test_client(sio_app)
    assert client1.is_connected()
    _join_and_collect(client1, combat_id)
    socketio.emit('combat_update', {'combat_id': combat_id}, room=f'combat_{combat_id}')
    names = [r['name'] for r in client1.get_received()]
    assert 'combat_update' in names
    client1.disconnect()

    # Session 2 (reconnexion après redémarrage serveur simulé) : le
    # client réémet join_combat sur son 'connect' (combat_sync.js) ;
    # il doit à nouveau recevoir les broadcasts de la room.
    client2 = socketio.test_client(sio_app)
    assert client2.is_connected()
    _join_and_collect(client2, combat_id)
    socketio.emit('combat_update', {'combat_id': combat_id}, room=f'combat_{combat_id}')
    names2 = [r['name'] for r in client2.get_received()]
    assert 'combat_update' in names2
    client2.disconnect()


def test_join_without_room_gets_no_broadcast(sio_app):
    """Contre-épreuve : sans join, aucun broadcast de room (la room est
    bien le mécanisme qui était perdu à la reconnexion)."""
    client = socketio.test_client(sio_app)
    socketio.emit('combat_update', {'combat_id': 777}, room='combat_777')
    names = [r['name'] for r in client.get_received()]
    assert 'combat_update' not in names
    client.disconnect()


def test_join_tolerates_invalid_payload(sio_app):
    client = socketio.test_client(sio_app)
    client.emit('join_combat', {})  # ne doit pas lever côté serveur
    client.emit('join_combat', {'combat_id': 'pas-un-nombre'})
    assert client.is_connected()
    client.disconnect()
