"""Lot C (2026-12-22) — Battle map juste.

- Conversion % plateau -> % image (miroir Python du moteur JS) :
  propriétés géométriques sur 3 ratios de cartes différents (critère
  du cadrage : aucun pion désaligné, aucune bande parasite — le plateau
  épouse le ratio de l'image, les coordonnées sont celles de l'image).
- Le moteur JS travaille en % image, grille en colonnes, plateau au
  ratio de l'image (preuves statiques).
- Modèle : colonnes de grille + version de coordonnées persistés.
"""
from pathlib import Path

import pytest
from flask import Flask

import app.models  # noqa: F401
from app.extensions import db
from app.models.combat import Combat
from app.utils.battlemap_coords import (
    board_pct_to_image_pct,
    contain_rect,
    convert_tokens,
    image_pct_to_board_pct,
)

ROOT = Path(__file__).resolve().parents[1]

# 3 cartes de ratios différents (critère d'acceptation du cadrage)
MAPS = [
    (1000, 1000),   # carrée
    (2000, 1000),   # panoramique 2:1
    (800, 1400),    # portrait
]


@pytest.mark.parametrize('image_w,image_h', MAPS)
def test_contain_rect_is_centered_and_fits(image_w, image_h):
    x, y, w, h = contain_rect(980, 560, image_w, image_h)
    assert x >= 0 and y >= 0 and x + w <= 980 and y + h <= 560
    assert abs((x + w / 2) - 490) < 0.01
    assert abs((y + h / 2) - 280) < 0.01
    # le ratio de l'image est préservé
    assert abs((w / h) - (image_w / image_h)) < 0.01


@pytest.mark.parametrize('image_w,image_h', MAPS)
def test_image_center_maps_from_board_center(image_w, image_h):
    # Le centre de l'image est au centre du plateau : 50/50 -> 50/50.
    x, y = board_pct_to_image_pct(50, 50, image_w, image_h)
    assert abs(x - 50) < 0.01 and abs(y - 50) < 0.01


@pytest.mark.parametrize('image_w,image_h', MAPS)
def test_roundtrip_board_image_board(image_w, image_h):
    # Aller-retour exact pour les points DANS le rectangle image.
    # (Un point dans les anciennes bandes est clampé dans l'image :
    # il y était de toute façon mal placé, c'est le bug corrigé.)
    rx, ry, rw, rh = contain_rect(980, 560, image_w, image_h)
    for fx, fy in [(0.25, 0.3), (0.5, 0.5), (0.8, 0.75), (0.1, 0.9)]:
        px = (rx + fx * rw) / 980 * 100
        py = (ry + fy * rh) / 560 * 100
        ix, iy = board_pct_to_image_pct(px, py, image_w, image_h)
        assert abs(ix - fx * 100) < 0.05 and abs(iy - fy * 100) < 0.05
        bx, by = image_pct_to_board_pct(ix, iy, image_w, image_h)
        assert abs(bx - px) < 0.05 and abs(by - py) < 0.05


def test_square_map_on_wide_board_had_bands_now_corrected():
    # Carte carrée sur plateau 980x560 : l'image occupait x in [210, 770].
    # Un pion à 50% du plateau = centre image ; un pion à 21.4% du
    # plateau (bord gauche de l'image) doit tomber à 0% de l'image.
    x, _ = board_pct_to_image_pct(21.43, 50, 1000, 1000)
    assert abs(x) < 0.5
    x2, _ = board_pct_to_image_pct(78.57, 50, 1000, 1000)
    assert abs(x2 - 100) < 0.5


def test_convert_tokens_clamps_and_keeps_ids():
    out = convert_tokens({'7': {'x': 50, 'y': 50}, '9': {'x': 0, 'y': 0}}, 1000, 1000)
    assert out['7'] == {'x': 50.0, 'y': 50.0}
    assert out['9']['x'] == 0.0  # clampé dans l'image


# ---------------- preuves statiques du moteur JS ----------------

def _js():
    return (ROOT / 'static/js/battlemap_canvas.js').read_text(encoding='utf-8')


def test_engine_uses_image_percent_everywhere():
    js = _js()
    assert 'worldToImagePct' in js
    assert '_boardPctToImagePct' in js  # conversion legacy explicite
    assert 'gridCellPx' in js and 'gridColumns' in js
    assert 'Grille (px)' not in js  # ancien réglage en pixels écran supprimé
    assert 'colonnes de la carte' in js


def test_engine_applies_board_ratio():
    js = _js()
    assert "battlemap-board--ratio" in js
    assert "--bm-ratio" in js
    for css in ('static/css/espace-combat.css', 'static/css/combat.css'):
        text = (ROOT / css).read_text(encoding='utf-8')
        assert 'battlemap-board--ratio' in text, css
        assert 'aspect-ratio: var(--bm-ratio)' in text, css


def test_templates_wire_grid_and_coords_version():
    mj = (ROOT / 'templates/combat.html').read_text(encoding='utf-8')
    player = (ROOT / 'templates/combat_player.html').read_text(encoding='utf-8')
    assert 'gridColumns' in mj and 'coordsVersion' in mj
    assert 'save_battlemap_grid' in mj
    assert 'canEditGrid: false' in player
    assert "coords_version: 2" in mj and "coords_version: 2" in player


# ---------------- persistance serveur ----------------

@pytest.fixture()
def app_ctx(tmp_path):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/lot_c.db',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def test_combat_model_has_grid_and_coords_columns(app_ctx):
    combat = Combat(name='Test', campaign_id=1, story_arc_id=1, episode_id=1,
                    battlemap_grid_cols=24)
    db.session.add(combat)
    db.session.commit()
    reloaded = Combat.query.get(combat.id)
    assert reloaded.battlemap_grid_cols == 24
    assert (reloaded.battlemap_coords_version or 1) == 1  # legacy par défaut
    reloaded.battlemap_coords_version = 2
    db.session.commit()
    assert Combat.query.get(combat.id).battlemap_coords_version == 2
