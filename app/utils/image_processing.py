"""Traitement d'images à l'upload (Lot 0 — performance).

Les pages servaient les originaux pleine taille (fonds de carte et
portraits). Ce module redimensionne et convertit en WebP dès l'ingestion :

- fond de battle map : plus grand côté limité à 1920 px ;
- portrait / token : vignette de 256x256 px maximum.

Robustesse d'abord : si Pillow n'est pas installé, si le fichier est une
vidéo, une image animée ou une image illisible, les fonctions renvoient
``None`` et l'appelant conserve le fichier original tel quel. Aucune
exception ne doit casser un upload.
"""
from __future__ import annotations

import os

BACKGROUND_MAX_SIZE = 1920
PORTRAIT_MAX_SIZE = 256
WEBP_QUALITY = 82

_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov"}


def _process_image(source_path: str, max_size: int) -> str | None:
    """Redimensionner et convertir en WebP l'image située à ``source_path``.

    Retourne le nouveau nom de fichier (basename, extension ``.webp``) ou
    ``None`` si le traitement n'est pas applicable ou a échoué — dans ce
    cas, le fichier original est laissé en place, inchangé.
    """
    if os.path.splitext(source_path or "")[1].lower() in _VIDEO_EXTENSIONS:
        return None

    try:
        from PIL import Image
    except ImportError:
        return None

    directory, filename = os.path.split(source_path)
    stem, _extension = os.path.splitext(filename)
    target_name = f"{stem}.webp"
    target_path = os.path.join(directory, target_name)

    try:
        with Image.open(source_path) as image:
            image.load()
            if getattr(image, "is_animated", False):
                # Ne pas aplatir une image animée (GIF/WebP animés).
                return None
            if image.mode in ("RGBA", "LA") or (
                image.mode == "P" and "transparency" in image.info
            ):
                # Préserver la transparence (alpha) des portraits/tokens.
                image = image.convert("RGBA")
            elif image.mode != "RGB":
                image = image.convert("RGB")
            image.thumbnail((max_size, max_size), Image.LANCZOS)
            image.save(target_path, "WEBP", quality=WEBP_QUALITY, method=6)
    except Exception:
        # Image illisible ou format non supporté : garder l'original.
        if os.path.abspath(target_path) != os.path.abspath(source_path):
            try:
                if os.path.exists(target_path):
                    os.remove(target_path)
            except OSError:
                pass
        return None

    if os.path.abspath(target_path) != os.path.abspath(source_path):
        try:
            os.remove(source_path)
        except OSError:
            pass
    return target_name


def process_background_image(source_path: str) -> str | None:
    """Traiter un fond de battle map : max 1920 px sur le plus grand côté, WebP."""
    return _process_image(source_path, BACKGROUND_MAX_SIZE)


def process_portrait_image(source_path: str) -> str | None:
    """Traiter un portrait / token : vignette 256x256 px maximum, WebP."""
    return _process_image(source_path, PORTRAIT_MAX_SIZE)
