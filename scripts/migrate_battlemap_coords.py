#!/usr/bin/env python3
"""Lot C — Migration des positions de tokens % plateau -> % image.

Pour chaque combat en battlemap_coords_version = 1 avec une image de
fond, convertit battlemap_tokens_json vers le système % image
(app.utils.battlemap_coords, hypothèse plateau legacy 980x560 —
voir le module pour les limites de cette hypothèse).

Sécurité (zéro perte) :
- DRY-RUN par défaut : aucune écriture sans --apply.
- Avant toute écriture, l'ancien JSON de chaque combat est sauvegardé
  dans backups/battlemap-coords-<timestamp>/<combat_id>.json.
- Les combats sans image, déjà en version 2, ou sans tokens sont
  ignorés (listés dans le rapport).

Usage (dans le conteneur web ou en local avec DATABASE_URL) :
    python scripts/migrate_battlemap_coords.py [--apply] [--uploads-dir static/uploads]
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # Pillow est déjà une dépendance du projet

from run import app
from app.extensions import db
from app.models.combat import Combat
from app.utils.battlemap_coords import convert_tokens


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='écrire réellement (défaut : dry-run)')
    parser.add_argument('--uploads-dir', default='static/uploads')
    args = parser.parse_args()

    uploads = Path(args.uploads_dir)
    backup_dir = Path('backups') / f"battlemap-coords-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

    with app.app_context():
        combats = Combat.query.filter(
            (Combat.battlemap_coords_version == 1) | (Combat.battlemap_coords_version.is_(None))
        ).all()
        print(f'{len(combats)} combat(s) en coordonnées legacy (version 1).')
        for combat in combats:
            label = f'combat {combat.id} ({combat.name!r})'
            if combat.battlemap_media_type != 'image' or not combat.battlemap_media_filename:
                print(f'- {label} : ignoré (pas d\'image de fond)')
                continue
            try:
                tokens = json.loads(combat.battlemap_tokens_json or '{}')
            except (TypeError, ValueError):
                print(f'- {label} : IGNORÉ (JSON de tokens illisible — aucune écriture)')
                continue
            if not tokens:
                if args.apply:
                    combat.battlemap_coords_version = 2
                    db.session.commit()
                print(f'- {label} : aucun token, simple marquage version 2')
                continue
            image_path = uploads / os.path.basename(combat.battlemap_media_filename)
            if not image_path.exists():
                print(f'- {label} : IGNORÉ (image introuvable : {image_path})')
                continue
            with Image.open(image_path) as img:
                image_w, image_h = img.size
            converted = convert_tokens(tokens, image_w, image_h)
            print(f'- {label} : image {image_w}x{image_h}, {len(converted)} token(s) converti(s)')
            if args.apply:
                backup_dir.mkdir(parents=True, exist_ok=True)
                (backup_dir / f'{combat.id}.json').write_text(
                    combat.battlemap_tokens_json or '{}', encoding='utf-8')
                combat.battlemap_tokens_json = json.dumps(converted)
                combat.battlemap_coords_version = 2
                db.session.commit()
                print(f'    -> écrit (sauvegarde : {backup_dir}/{combat.id}.json)')
        if not args.apply:
            print('DRY-RUN : aucune écriture. Relancer avec --apply pour appliquer.')


if __name__ == '__main__':
    main()
