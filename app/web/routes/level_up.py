"""Lot G (2026-12-22) — Tunnel guidé de montée de niveau.

GET  /level-up/<template_id> : le plan en 12 étapes pour la classe
     choisie (paramètre ?class=<class_id>), avec les formulaires de choix.
POST /level-up/<template_id>/apply : applique les choix validés,
     journalise et régénère la fiche PDF versionnée.
"""
import json

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for

from app.application.use_cases.level_up_service import LevelUpError, LevelUpService
from app.models.character import CharacterTemplate
from app.utils.decorators import login_required

bp = Blueprint('level_up', __name__, url_prefix='/level-up')

# Classes connues : id -> nom FR (miroir de class_catalog.json)
CLASS_NAMES_FR = {
    'barbarian': 'Barbare', 'bard': 'Barde', 'cleric': 'Clerc', 'druid': 'Druide',
    'sorcerer': 'Ensorceleur', 'fighter': 'Guerrier', 'wizard': 'Magicien',
    'monk': 'Moine', 'warlock': 'Occultiste', 'paladin': 'Paladin',
    'ranger': 'Rôdeur', 'rogue': 'Roublard',
}


def _get_character(template_id):
    character = CharacterTemplate.query.get_or_404(template_id)
    user = g.current_user
    if character.owner_id != user.id and user.role != 'Admin':
        # Le MJ de la campagne peut aussi faire monter les PJ de sa campagne.
        campaign = getattr(character, 'campaign', None)
        if not (campaign and user.is_mj_of(campaign)):
            flash('Accès refusé à ce personnage.', 'error')
            return None
    return character


@bp.route('/<int:template_id>')
@login_required
def tunnel(template_id):
    character = _get_character(template_id)
    if character is None:
        return redirect(url_for('main.index'))
    classes = LevelUpService.character_classes(character)
    target_class = request.args.get('class') or next(iter(classes), 'fighter')
    try:
        plan = LevelUpService.build_plan(character, target_class)
    except LevelUpError as exc:
        flash(str(exc), 'error')
        plan = None
    history = []
    if getattr(character, 'level_history_json', None):
        try:
            history = json.loads(character.level_history_json) or []
        except (TypeError, ValueError):
            history = []
    return render_template('level_up/tunnel.html', character=character,
                           classes=classes, target_class=target_class,
                           class_names=CLASS_NAMES_FR, plan=plan, history=history)


@bp.route('/<int:template_id>/apply', methods=['POST'])
@login_required
def apply(template_id):
    character = _get_character(template_id)
    if character is None:
        return redirect(url_for('main.index'))
    target_class = request.form.get('target_class', '')
    asi = {}
    for ability in ('strength', 'dexterity', 'constitution', 'intelligence', 'wisdom', 'charisma'):
        raw = request.form.get(f'asi_{ability}', type=int)
        if raw:
            asi[ability] = raw
    choices = {
        'hp_mode': request.form.get('hp_mode', 'fixed'),
        'hp_roll': request.form.get('hp_roll', type=int),
        'subclass_id': request.form.get('subclass_id') or None,
        'feat_id': request.form.get('feat_id') or None,
        'asi': asi,
        'epic_boon_ability': request.form.get('epic_boon_ability') or None,
    }
    try:
        result = LevelUpService.apply_level_up(
            character, target_class, choices=choices,
            upload_folder=current_app.config.get('UPLOAD_FOLDER'))
        record = result['record']
        flash(f"Montée de niveau appliquée : niveau total {record['total_level_after']}, "
              f"+{record['hp_gain']} PV. Fiche PDF régénérée : {record['pdf_filename'] or 'voir le journal'}.",
              'success')
    except LevelUpError as exc:
        flash(str(exc), 'error')
    except Exception:  # noqa: BLE001 - ne pas casser le tunnel sur le PDF
        current_app.logger.exception('Échec de montée de niveau (template %s)', template_id)
        flash('La montée de niveau a échoué. Réessayez ou prévenez le MJ.', 'error')
    return redirect(url_for('level_up.tunnel', template_id=template_id, **{'class': target_class}))
