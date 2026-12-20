"""Routes pour la gestion des combattants individuels."""
from flask import Blueprint, request, redirect, url_for, flash, g

from app.application.use_cases import CombatantService
from app.extensions import db
from app.models import Combatant, CombatLog
from app.utils.decorators import login_required
from app.web.routes.combat import broadcast_combat_update


bp = Blueprint('combatant', __name__, url_prefix='/combatant')


def _can_manage_combatant(combatant):
    combat = combatant.combat
    if g.current_user.role == 'Admin':
        return True
    if combat.campaign:
        return g.current_user.is_mj_of(combat.campaign)
    return g.current_user.has_mj_capability()


def _deny(combat_id):
    flash('Action reservee au MJ proprietaire.', 'error')
    return redirect(url_for('combat.view_combat_player', combat_id=combat_id))


def _fix_self_targeted_log(combatant):
    """Corriger le journal quand l'acteur enregistré est la cible elle-même.

    Cause racine de l'anomalie « Gobelin 3 inflige 7 dégâts à Gobelin 3 » :
    CombatantService enregistre chaque CombatLog avec
    actor_id = combattant dont c'est le tour (get_current_actor), alors que
    la route ne fait qu'APPLIQUER l'action à la cible désignée par le MJ.
    Quand le MJ applique des dégâts/soins/une condition au combattant dont
    c'est justement le tour (dégâts d'opportunité, piège, chute…), le
    journal prétendait donc que la cible s'était attaquée elle-même.

    Correction : si le dernier log de cette cible a actor_id == target_id,
    la source est neutralisée (actor_id = None, rendu « Inconnu » par le
    résumé) — l'entrée conserve la cible, le type et le montant exacts,
    qui sont les faits réellement saisis par le MJ. Quand l'acteur du tour
    est différent de la cible, le log est laissé tel quel : l'attribution
    à l'acteur du tour reste le comportement existant.
    """
    log = (
        CombatLog.query
        .filter_by(combat_id=combatant.combat_id, target_id=combatant.id)
        .order_by(CombatLog.id.desc())
        .first()
    )
    if log is not None and log.actor_id is not None and log.actor_id == log.target_id:
        log.actor_id = None
        db.session.commit()


@bp.route('/<int:id>/delete', methods=['POST'])
@login_required
def delete_combatant(id):
    """Supprimer un combattant."""
    combatant = Combatant.query.get_or_404(id)
    if not _can_manage_combatant(combatant):
        return _deny(combatant.combat_id)

    combat_id = CombatantService.delete_combatant(id)
    broadcast_combat_update(combat_id)
    return redirect(url_for('combat.view_combat', combat_id=combat_id))


@bp.route('/<int:id>/toggle_visibility')
@login_required
def toggle_visibility(id):
    """Basculer la visibilite d'un combattant."""
    combatant = Combatant.query.get_or_404(id)
    if not _can_manage_combatant(combatant):
        return _deny(combatant.combat_id)

    combatant = CombatantService.toggle_visibility(id)
    broadcast_combat_update(combatant.combat_id)
    return redirect(url_for('combat.view_combat', combat_id=combatant.combat_id))


@bp.route('/<int:id>/toggle_fled')
@login_required
def toggle_fled(id):
    """Basculer l'etat de fuite d'un combattant."""
    combatant = Combatant.query.get_or_404(id)
    if not _can_manage_combatant(combatant):
        return _deny(combatant.combat_id)

    combatant = CombatantService.toggle_fled_status(id)
    _fix_self_targeted_log(combatant)
    broadcast_combat_update(combatant.combat_id)
    return redirect(url_for('combat.view_combat', combat_id=combatant.combat_id))


@bp.route('/<int:id>/damage', methods=['POST'])
@login_required
def damage(id):
    """Infliger des degats a un combattant."""
    combatant = Combatant.query.get_or_404(id)
    if not _can_manage_combatant(combatant):
        return _deny(combatant.combat_id)

    amount = int(request.form['amount'])
    combatant = CombatantService.apply_damage(id, amount)
    _fix_self_targeted_log(combatant)
    broadcast_combat_update(combatant.combat.id)
    return redirect(url_for('combat.view_combat', combat_id=combatant.combat.id))


@bp.route('/<int:id>/heal', methods=['POST'])
@login_required
def heal(id):
    """Soigner un combattant."""
    combatant = Combatant.query.get_or_404(id)
    if not _can_manage_combatant(combatant):
        return _deny(combatant.combat_id)

    amount = int(request.form['amount'])
    combatant = CombatantService.apply_heal(id, amount)
    _fix_self_targeted_log(combatant)
    broadcast_combat_update(combatant.combat.id)
    return redirect(url_for('combat.view_combat', combat_id=combatant.combat_id))


@bp.route('/<int:id>/modify_ac', methods=['POST'])
@login_required
def modify_ac(id):
    """Modifier la CA d'un combattant."""
    combatant = Combatant.query.get_or_404(id)
    if not _can_manage_combatant(combatant):
        return _deny(combatant.combat_id)

    amount = int(request.form['amount'])
    combatant = CombatantService.modify_ac(id, amount)
    _fix_self_targeted_log(combatant)
    broadcast_combat_update(combatant.combat.id)
    return redirect(url_for('combat.view_combat', combat_id=combatant.combat.id))


@bp.route('/<int:id>/modify_temp_hp', methods=['POST'])
@login_required
def modify_temp_hp(id):
    """Modifier les PV temporaires d'un combattant."""
    combatant = Combatant.query.get_or_404(id)
    if not _can_manage_combatant(combatant):
        return _deny(combatant.combat_id)

    amount = int(request.form['amount'])
    combatant = CombatantService.modify_temp_hp(id, amount)
    _fix_self_targeted_log(combatant)
    broadcast_combat_update(combatant.combat.id)
    return redirect(url_for('combat.view_combat', combat_id=combatant.combat.id))


@bp.route('/<int:id>/toggle_condition/<condition>')
@login_required
def toggle_condition(id, condition):
    """Basculer une condition sur un combattant."""
    combatant = Combatant.query.get_or_404(id)
    if not _can_manage_combatant(combatant):
        return _deny(combatant.combat_id)

    combatant = CombatantService.toggle_condition(id, condition)
    _fix_self_targeted_log(combatant)
    broadcast_combat_update(combatant.combat.id)
    return redirect(url_for('combat.view_combat', combat_id=combatant.combat.id))
