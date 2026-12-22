"""Lot C (2026-12-22) — Coordonnées battle map unifiées sur l'image.

Avant : trois systèmes incompatibles (pions en % du plateau entier,
image dessinée en « contain » dans un sous-rectangle, grille en pixels
écran). Dès qu'il y avait des bandes, pions et grille se désalignaient.

Après : UN seul système — les pourcentages DE L'IMAGE (0-100 sur la
largeur/hauteur réelles de l'image). Le plateau épouse le ratio de
l'image (plus de bandes), la grille est définie en nombre de colonnes
de la carte, et les positions legacy (version 1, % du plateau) sont
converties par les fonctions ci-dessous — utilisées par le script de
migration `scripts/migrate_battlemap_coords.py` et reflétées à
l'identique dans `static/js/battlemap_canvas.js`.

Géométrie legacy : le plateau faisait au maximum 980 px de large pour
560 px de haut (CSS historique), l'image y était centrée en « contain ».
La largeur réelle du plateau au moment de l'enregistrement dépendait de
la fenêtre du MJ : la conversion des anciennes positions est donc un
best-effort documenté (hypothèse 980x560), jamais appliquée sans
sauvegarde préalable du JSON d'origine (script de migration).
"""

LEGACY_BOARD_WIDTH = 980.0
LEGACY_BOARD_HEIGHT = 560.0

COORDS_VERSION_LEGACY_BOARD = 1
COORDS_VERSION_IMAGE = 2


def _clamp_pct(value):
    return max(0.0, min(100.0, float(value)))


def contain_rect(board_w, board_h, image_w, image_h):
    """Rectangle (x, y, w, h) de l'image dessinée en « contain »."""
    scale = min(board_w / image_w, board_h / image_h)
    w = image_w * scale
    h = image_h * scale
    return (board_w - w) / 2.0, (board_h - h) / 2.0, w, h


def board_pct_to_image_pct(x_pct, y_pct, image_w, image_h,
                           board_w=LEGACY_BOARD_WIDTH,
                           board_h=LEGACY_BOARD_HEIGHT):
    """Convertit une position legacy (% du plateau) en % de l'image."""
    rect_x, rect_y, rect_w, rect_h = contain_rect(board_w, board_h, image_w, image_h)
    world_x = (float(x_pct) / 100.0) * board_w
    world_y = (float(y_pct) / 100.0) * board_h
    return (
        _clamp_pct((world_x - rect_x) / rect_w * 100.0),
        _clamp_pct((world_y - rect_y) / rect_h * 100.0),
    )


def image_pct_to_board_pct(x_pct, y_pct, image_w, image_h,
                           board_w=LEGACY_BOARD_WIDTH,
                           board_h=LEGACY_BOARD_HEIGHT):
    """Conversion inverse (affichage legacy / vérifications)."""
    rect_x, rect_y, rect_w, rect_h = contain_rect(board_w, board_h, image_w, image_h)
    world_x = rect_x + (float(x_pct) / 100.0) * rect_w
    world_y = rect_y + (float(y_pct) / 100.0) * rect_h
    return (
        _clamp_pct(world_x / board_w * 100.0),
        _clamp_pct(world_y / board_h * 100.0),
    )


def convert_tokens(tokens, image_w, image_h,
                   board_w=LEGACY_BOARD_WIDTH, board_h=LEGACY_BOARD_HEIGHT):
    """Convertit tout un dict de tokens {id: {x, y}} (version 1 -> 2)."""
    converted = {}
    for token_id, pos in (tokens or {}).items():
        try:
            x, y = board_pct_to_image_pct(pos.get('x', 0), pos.get('y', 0),
                                          image_w, image_h, board_w, board_h)
        except (TypeError, ValueError, AttributeError):
            continue
        converted[str(token_id)] = {'x': round(x, 3), 'y': round(y, 3)}
    return converted
