"""Icônes PWA générées à la volée (refonte lot 5).

Les icônes (192, 512, maskable) sont des PNG binaires : la procédure de
poussée du dépôt ne transporte que des fichiers texte, elles ne peuvent donc
pas vivre dans le dépôt. Elles sont rendues par Pillow (déjà dépendance du
projet depuis le lot 0) : fond rose de marque #fe2c9b, lettre « E » blanche.
Le rendu est déterministe et mis en cache mémoire au premier appel.
"""
from __future__ import annotations

import io

BRAND_PINK = (254, 44, 155, 255)  # #fe2c9b
WHITE = (255, 255, 255, 255)

_CACHE: dict[tuple[int, bool], bytes] = {}

_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
)


def _load_font(size_px: int):
    from PIL import ImageFont

    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size_px)
        except Exception:
            continue
    # Repli : police par défaut de Pillow (vectorielle depuis Pillow 10).
    try:
        return ImageFont.load_default(size=size_px)
    except TypeError:
        return ImageFont.load_default()


def render_icon(size: int, maskable: bool = False) -> bytes:
    """PNG (bytes) de l'icône ExalQuest à la taille demandée."""
    key = (size, maskable)
    if key in _CACHE:
        return _CACHE[key]

    from PIL import Image, ImageDraw

    if maskable:
        # Zone de sécurité : le motif tient dans les 80 % centraux, fond
        # arrondi posé sur de la transparence.
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        inset = int(size * 0.10)
        radius = int(size * 0.20)
        draw.rounded_rectangle(
            [inset, inset, size - inset, size - inset],
            radius=radius, fill=BRAND_PINK,
        )
        letter_box = size - 2 * inset
    else:
        canvas = Image.new("RGBA", (size, size), BRAND_PINK)
        draw = ImageDraw.Draw(canvas)
        letter_box = size

    font = _load_font(int(letter_box * 0.62))
    draw.text(
        (size / 2, size / 2), "E", font=font, fill=WHITE, anchor="mm",
    )

    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG")
    data = buffer.getvalue()
    _CACHE[key] = data
    return data
