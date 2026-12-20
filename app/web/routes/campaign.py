# Migrated to app.web.routes
"""Routes pour la gestion des campagnes"""
from datetime import datetime

from flask import Blueprint, render_template, request, redirect, url_for, flash, session, g
from app.application.use_cases.campaign_service import CampaignService
from app.application.use_cases.auth_service import AuthService
from app.application.use_cases.email_service import EmailService
from app.application.use_cases.notification_service import NotificationService
from app.utils.decorators import login_required, mj_or_admin_required
from app.models.campaign import (
    Campaign,
    CampaignSession,
    CampaignMember,
    CampaignInvitation,
    JoinRequest,
    CampaignInspirationLog,
)
from app.models.combat import Combat
from app.models.episode import Episode
from app.models.user import User
from app.models import CharacterTemplate
from app.extensions import db

# Créer le blueprint
bp = Blueprint('campaign', __name__, url_prefix='/campaign')


@bp.route('/create', methods=['GET', 'POST'])
@login_required
def create_campaign():
    """Créer une nouvelle campagne AVEC gestion public/privé"""
    if request.method == 'POST':
        name = request.form['name']
        description = request.form.get('description', '')
        is_public = bool(request.form.get('is_public', False))  # ✅ AJOUT

        campaign = CampaignService.create_campaign(name, description, g.current_user.id, is_public)
        flash(f'Campagne "{campaign.name}" créée avec succès !', 'success')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign.id))

    return render_template('campaign/create_campaign.html')


# app/routes/campaign.py - MODIFIER cette méthode view_campaign

@bp.route('/<int:campaign_id>')
@login_required
def view_campaign(campaign_id):
    """Afficher le tableau de bord d'une campagne"""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign:
        flash('Campagne non trouvée ou accès interdit.', 'error')
        return redirect(url_for('main.index'))

    # Refonte lot 1 : ouvrir une campagne la rend « active » (contexte de
    # navigation et fil d'Ariane).
    from app.utils.campaign_context import set_active_campaign
    set_active_campaign(g.current_user, campaign.id)

    # Récupérer les membres
    members = CampaignMember.query.filter_by(campaign_id=campaign_id).all()

    # ✅ NOUVEAU : Récupérer les PJ de la campagne
    campaign_pjs = CharacterTemplate.query.filter(
        CharacterTemplate.character_type == 'PJ',
        CharacterTemplate.is_active.is_(True),
        (
            (CharacterTemplate.campaign_id == campaign_id) |
            CharacterTemplate.campaigns.any(id=campaign_id)
        )
    ).all()

    visible_campaign_pjs = [
        pj for pj in campaign_pjs
        if pj.can_be_viewed_by(g.current_user, campaign)
    ]

    combats_count = Combat.query.filter_by(campaign_id=campaign_id).count()

    visible_campaign_pnjs = [
        pnj for pnj in campaign.characters
        if pnj.character_type == 'PNJ' and pnj.is_active and (g.current_user.is_mj_of(campaign) or pnj.is_shared)
    ]

    current_arc = next((arc for arc in campaign.story_arcs if arc.status == 'en_cours'), None)

    campaign_sessions = CampaignSession.query.filter_by(campaign_id=campaign.id).order_by(
        CampaignSession.scheduled_for.asc()
    ).all()
    campaign_episodes = Episode.query.join(Episode.story_arc).filter(
        Episode.story_arc.has(campaign_id=campaign.id)
    ).order_by(Episode.created_at.desc()).all()

    inspiration_logs = CampaignInspirationLog.query.filter_by(
        campaign_id=campaign.id
    ).order_by(CampaignInspirationLog.created_at.desc()).limit(20).all()

    # Onglets rendus côté serveur (refonte lot 1) : ?onglet= valide ou défaut.
    valid_tabs = ('apercu', 'arcs', 'episodes', 'combats', 'personnages', 'journal')
    active_tab = request.args.get('onglet', 'apercu')
    if active_tab not in valid_tabs:
        active_tab = 'apercu'

    campaign_combats = Combat.query.filter_by(campaign_id=campaign_id).order_by(
        Combat.created_at.desc()
    ).all()

    journal_entries = CampaignInspirationLog.query.filter_by(
        campaign_id=campaign.id
    ).order_by(CampaignInspirationLog.created_at.desc()).limit(50).all()

    # PJ du joueur courant pouvant être ajoutés à cette campagne
    available_player_pjs = []
    player_campaign_pjs = []
    if not g.current_user.is_mj_of(campaign):
        available_player_pjs = CharacterTemplate.query.filter_by(
            owner_id=g.current_user.id,
            character_type='PJ',
            is_active=True
        ).filter(
            ~CharacterTemplate.campaigns.any(id=campaign_id)
        ).order_by(CharacterTemplate.name.asc()).all()

        # Les PJ du joueur dans cette campagne doivent toujours rester visibles pour leur propriétaire
        player_campaign_pjs = [
            pj for pj in campaign_pjs
            if pj.owner_id == g.current_user.id
        ]

    # Récupérer les invitations en attente (si MJ)
    invitations = []
    join_requests = []
    if g.current_user.is_mj_of(campaign):
        invitations = CampaignInvitation.query.filter_by(
            campaign_id=campaign_id,
            is_accepted=False,
            is_declined=False
        ).all()

        join_requests = JoinRequest.query.filter_by(
            campaign_id=campaign_id,
            is_pending=True
        ).all()

    return render_template(
        'campaign/dashboard.html',
        campaign=campaign,
        members=members,
        campaign_pjs=campaign_pjs,  # ✅ NOUVEAU
        visible_campaign_pjs=visible_campaign_pjs,
        invitations=invitations,
        join_requests=join_requests,
        is_mj=g.current_user.is_mj_of(campaign),
        combats_count=combats_count,
        current_arc=current_arc,
        campaign_sessions=campaign_sessions,
        campaign_episodes=campaign_episodes,
        inspiration_logs=inspiration_logs,
        available_player_pjs=available_player_pjs,
        player_campaign_pjs=player_campaign_pjs,
        visible_campaign_pnjs=visible_campaign_pnjs,
        active_tab=active_tab,
        campaign_combats=campaign_combats,
        journal_entries=journal_entries
    )


@bp.route('/<int:campaign_id>/inspiration/update', methods=['POST'])
@login_required
def update_inspiration_points(campaign_id):
    """Ajuster les points d'inspiration communs (MJ uniquement)."""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign:
        flash('Campagne non trouvée ou accès interdit.', 'error')
        return redirect(url_for('main.index'))

    if not g.current_user.is_mj_of(campaign):
        flash("Seul le MJ peut modifier les points d'inspiration.", 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign.id))

    episode_id = request.form.get('episode_id', type=int)
    delta = request.form.get('delta', type=int)

    if episode_id is None or delta is None:
        flash('Episode et ajustement obligatoires.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign.id))

    if delta == 0:
        flash("L'ajustement doit être différent de 0.", 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign.id))

    episode = Episode.query.join(Episode.story_arc).filter(
        Episode.id == episode_id,
        Episode.story_arc.has(campaign_id=campaign.id)
    ).first()
    if not episode:
        flash("L'épisode sélectionné n'appartient pas à cette campagne.", 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign.id))

    previous_total = campaign.inspiration_points or 0
    new_total = previous_total + delta
    if new_total < 0:
        flash("Impossible d'avoir un total de points d'inspiration négatif.", 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign.id))

    campaign.inspiration_points = new_total
    db.session.add(CampaignInspirationLog(
        campaign_id=campaign.id,
        episode_id=episode.id,
        adjusted_by_user_id=g.current_user.id,
        delta=delta,
        previous_total=previous_total,
        new_total=new_total,
    ))
    db.session.commit()

    if delta > 0:
        flash(f'+{delta} point(s) d’inspiration ajouté(s) au pot commun.', 'success')
    else:
        flash(f'{abs(delta)} point(s) d’inspiration retiré(s) du pot commun.', 'success')
    return redirect(url_for('campaign.view_campaign', campaign_id=campaign.id))


@bp.route('/<int:campaign_id>/invite', methods=['POST'])
@login_required
def invite_user(campaign_id):
    """Inviter un utilisateur à rejoindre la campagne"""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut inviter des joueurs.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    email_or_username = request.form['email_or_username']
    result = CampaignService.invite_user(campaign_id, email_or_username, g.current_user.id)

    if 'error' in result:
        flash(result['error'], 'error')
    else:
        flash(result['message'], 'success')

    return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))


@bp.route('/accept/<token>')
@login_required
def accept_invitation(token):
    """Accepter une invitation à rejoindre une campagne"""
    result = CampaignService.accept_invitation(token, g.current_user.id)

    if 'error' in result:
        flash(result['error'], 'error')
        return redirect(url_for('main.index'))

    flash(f'Vous avez rejoint la campagne "{result["campaign"].name}" !', 'success')
    return redirect(url_for('campaign.view_campaign', campaign_id=result["campaign"].id))


@bp.route('/decline/<token>')
@login_required
def decline_invitation(token):
    """Refuser une invitation a rejoindre une campagne."""
    result = CampaignService.decline_invitation(token, g.current_user.id)

    if 'error' in result:
        flash(result['error'], 'error')
    else:
        flash('Invitation refusee.', 'info')

    return redirect(url_for('main.index'))


@bp.route('/invitation/<int:campaign_id>/review')
@login_required
def review_invitation(campaign_id):
    """Afficher une page dédiée pour accepter/refuser une invitation de campagne."""
    invitation = CampaignService.get_pending_invitation_for_user(campaign_id, g.current_user.id)

    if not invitation:
        flash('Invitation introuvable ou déjà traitée.', 'error')
        return redirect(url_for('notification.index'))

    return render_template(
        'campaign/review_invitation.html',
        campaign=invitation.campaign,
        invitation=invitation,
    )


@bp.route('/<int:campaign_id>/request_join', methods=['POST'])
@login_required
def request_join(campaign_id):
    """Demander à rejoindre une campagne - AVEC VÉRIFICATION PUBLIC/PRIVÉ"""
    message = request.form.get('message', '')
    result = CampaignService.request_to_join(campaign_id, g.current_user.id, message)

    if 'error' in result:
        flash(result['error'], 'error')
    else:
        flash(result['message'], 'success')

    return redirect(url_for('main.index'))


@bp.route('/join_request/<int:request_id>/approve', methods=['POST'])
@login_required
def approve_join_request(request_id):
    """Approuver une demande de rejoindre"""
    result = CampaignService.approve_join_request(request_id, g.current_user.id)

    if 'error' in result:
        flash(result['error'], 'error')
    else:
        flash(result['message'], 'success')

    # Rediriger vers la campagne
    join_request = JoinRequest.query.get(request_id)
    if join_request:
        return redirect(url_for('campaign.view_campaign', campaign_id=join_request.campaign_id))

    return redirect(url_for('main.index'))


@bp.route('/join_request/<int:request_id>/reject', methods=['POST'])
@login_required
def reject_join_request(request_id):
    """Refuser une demande de rejoindre."""
    join_request = JoinRequest.query.get_or_404(request_id)
    campaign_id = join_request.campaign_id

    result = CampaignService.reject_join_request(request_id, g.current_user.id)
    if 'error' in result:
        flash(result['error'], 'error')
    else:
        flash(result['message'], 'success')

    return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))


@bp.route('/<int:campaign_id>/add_pj', methods=['POST'])
@login_required
def add_player_character(campaign_id):
    """Associer un PJ du joueur connecté à la campagne."""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign:
        flash('Campagne non trouvée ou accès interdit.', 'error')
        return redirect(url_for('main.index'))

    if g.current_user.is_mj_of(campaign):
        flash('Cette action est réservée aux joueurs de la campagne.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    character_id = request.form.get('character_id', type=int)
    if not character_id:
        flash('Veuillez sélectionner un PJ.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    character = CharacterTemplate.query.filter_by(
        id=character_id,
        owner_id=g.current_user.id,
        character_type='PJ',
        is_active=True
    ).first()

    if not character:
        flash('PJ introuvable ou non autorisé.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    if campaign not in character.campaigns:
        character.campaigns.append(campaign)
    character.campaign_id = campaign_id
    db.session.commit()

    NotificationService.create_notification(
        campaign.mj_id,
        "Nouveau PJ dans la campagne",
        f'{g.current_user.username} a ajouté son PJ "{character.name}" à la campagne "{campaign.name}".',
        kind='player_pj_added',
        campaign_id=campaign.id,
    )

    flash(f'🎉 {character.name} est maintenant associé à cette campagne !', 'success')
    return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))


@bp.route('/<int:campaign_id>/assign_pj', methods=['POST'])
@login_required
def assign_player_character(campaign_id):
    """Transférer un PJ du MJ vers un joueur membre de la campagne."""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign:
        flash('Campagne non trouvée ou accès interdit.', 'error')
        return redirect(url_for('main.index'))

    if not g.current_user.is_mj_of(campaign):
        flash("Seul le MJ peut attribuer un PJ à un joueur.", 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    character_id = request.form.get('character_id', type=int)
    recipient_user_id = request.form.get('recipient_user_id', type=int)
    if not character_id or not recipient_user_id:
        flash('Veuillez sélectionner un PJ et un joueur.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    recipient_membership = CampaignMember.query.filter_by(
        campaign_id=campaign.id,
        user_id=recipient_user_id,
    ).first()
    if not recipient_membership:
        flash("Le joueur sélectionné n'est pas membre de cette campagne.", 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    character = CharacterTemplate.query.filter_by(
        id=character_id,
        character_type='PJ',
        is_active=True,
    ).first()
    if not character:
        flash('PJ introuvable.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    if character.owner_id != g.current_user.id:
        flash("Vous ne pouvez attribuer que des PJ dont vous êtes propriétaire.", 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    is_character_in_campaign = (
        character.campaign_id == campaign.id or campaign in character.campaigns
    )
    if not is_character_in_campaign:
        flash("Ce PJ n'est pas rattaché à cette campagne.", 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    character.owner_id = recipient_user_id
    character.player_name = recipient_membership.user.username
    character.campaign_id = campaign.id
    if campaign not in character.campaigns:
        character.campaigns.append(campaign)
    db.session.commit()

    NotificationService.create_notification(
        user_id=recipient_user_id,
        title='Nouveau PJ attribué',
        message=(
            f'Le MJ vous a attribué le PJ "{character.name}" '
            f'dans la campagne "{campaign.name}".'
        ),
        kind='player_pj_assigned',
        campaign_id=campaign.id,
    )
    recipient_user = recipient_membership.user
    if recipient_user and recipient_user.email:
        campaign_url = url_for('campaign.view_campaign', campaign_id=campaign.id, _external=True)
        EmailService.send_pj_assignment_email(
            user_email=recipient_user.email,
            username=recipient_user.username,
            campaign_name=campaign.name,
            character_name=character.name,
            campaign_url=campaign_url,
        )

    flash(
        f'🎁 {character.name} est maintenant attribué à {recipient_membership.user.username}.',
        'success',
    )
    return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))


@bp.route('/<int:campaign_id>/leave', methods=['POST'])
@login_required
def leave_campaign(campaign_id):
    """Quitter une campagne"""
    result = CampaignService.leave_campaign(campaign_id, g.current_user.id)

    if 'error' in result:
        flash(result['error'], 'error')
    else:
        flash(result['message'], 'success')
        return redirect(url_for('main.index'))

    return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))


@bp.route('/list')
def list_campaigns():
    """Lister toutes les campagnes - Accessible à tous"""
    from flask import session

    # Recherche par nom et tri (refonte lot 1), sans changement de périmètre.
    search_query = (request.args.get('q') or '').strip()
    sort_mode = request.args.get('tri') or 'recent'
    if sort_mode not in ('recent', 'nom'):
        sort_mode = 'recent'

    def _filter_and_sort(campaign_list):
        result = list(campaign_list or [])
        if search_query:
            needle = search_query.lower()
            result = [c for c in result if needle in (c.name or '').lower()]
        if sort_mode == 'nom':
            result.sort(key=lambda c: (c.name or '').lower())
        else:
            result.sort(key=lambda c: c.created_at or datetime.min, reverse=True)
        return result

    # Si connecté : ses campagnes + campagnes publiques disponibles
    if 'user_id' in session:
        user_campaigns = _filter_and_sort(g.current_user.get_campaigns())

        # Campagnes publiques où il peut demander à rejoindre
        available_campaigns = _filter_and_sort(
            CampaignService.get_public_campaigns_for_user(g.current_user.id)
        )

        return render_template(
            'campaign/list_campaigns.html',
            user_campaigns=user_campaigns,
            public_campaigns=available_campaigns,
            search_query=search_query,
            sort_mode=sort_mode
        )

    # Si non connecté : seulement campagnes publiques
    else:
        public_campaigns = _filter_and_sort(CampaignService.get_public_campaigns())
        return render_template(
            'campaign/public_campaigns.html',
            public_campaigns=public_campaigns,
            search_query=search_query,
            sort_mode=sort_mode
        )


@bp.route('/<int:campaign_id>/settings')
@login_required
def campaign_settings(campaign_id):
    """Paramètres de la campagne (MJ uniquement)"""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut modifier les paramètres de la campagne.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    members = CampaignMember.query.filter_by(campaign_id=campaign_id).all()

    return render_template(
        'campaign/settings.html',
        campaign=campaign,
        members=members
    )


@bp.route('/<int:campaign_id>/update', methods=['POST'])
@login_required
def update_campaign(campaign_id):
    """Mettre a jour une campagne (MJ proprietaire)."""
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    is_public = bool(request.form.get('is_public'))

    result = CampaignService.update_campaign(
        campaign_id=campaign_id,
        user_id=g.current_user.id,
        name=name or None,
        description=description,
        is_public=is_public,
    )

    if 'error' in result:
        flash(result['error'], 'error')
    else:
        flash('Campagne mise a jour avec succes.', 'success')

    return redirect(url_for('campaign.campaign_settings', campaign_id=campaign_id))


@bp.route('/<int:campaign_id>/delete', methods=['POST'])
@login_required
def delete_campaign(campaign_id):
    """Supprimer une campagne (MJ proprietaire)."""
    result = CampaignService.delete_campaign(campaign_id, g.current_user.id)

    if 'error' in result:
        flash(result['error'], 'error')
        return redirect(url_for('campaign.campaign_settings', campaign_id=campaign_id))

    flash('Campagne supprimee.', 'success')
    return redirect(url_for('main.index'))


@bp.route('/<int:campaign_id>/remove_member/<int:user_id>', methods=['POST'])
@login_required
def remove_member(campaign_id, user_id):
    """Retirer un membre de la campagne (MJ uniquement)"""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut retirer des membres.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    member = CampaignMember.query.filter_by(
        campaign_id=campaign_id,
        user_id=user_id
    ).first()

    if member:
        removed_username = member.user.username
        CampaignService.detach_member_characters_from_campaign(campaign_id, user_id)
        db.session.delete(member)
        db.session.commit()

        NotificationService.create_notification(
            user_id=user_id,
            title="Retrait de campagne",
            message=f'Le MJ vous a retiré de la campagne "{campaign.name}".',
            kind='campaign_member_removed',
            campaign_id=campaign.id,
        )
        flash(f'Membre {removed_username} retiré de la campagne.', 'success')

    return redirect(url_for('campaign.campaign_settings', campaign_id=campaign_id))


@bp.route('/<int:campaign_id>/sessions/create', methods=['POST'])
@login_required
def create_campaign_session(campaign_id):
    """Créer une nouvelle date de session (MJ uniquement)."""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut planifier une session.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    scheduled_for_raw = request.form.get('scheduled_for', '').strip()
    if not scheduled_for_raw:
        flash('Veuillez renseigner une date et une heure.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    try:
        scheduled_for = datetime.strptime(scheduled_for_raw, '%Y-%m-%dT%H:%M')
    except ValueError:
        flash('Format de date invalide.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    session_entry = CampaignSession(campaign_id=campaign.id, scheduled_for=scheduled_for)
    db.session.add(session_entry)
    db.session.commit()

    NotificationService.create_campaign_notification(
        campaign,
        title='Nouvelle session planifiée',
        message=f'Le MJ a planifié une session le {scheduled_for.strftime("%d/%m/%Y à %Hh%M")}.',
        kind='campaign_session_created',
        include_mj=False,
    )

    flash('Session planifiée avec succès.', 'success')
    return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))


@bp.route('/<int:campaign_id>/sessions/<int:session_id>/update', methods=['POST'])
@login_required
def update_campaign_session(campaign_id, session_id):
    """Modifier une date de session (MJ uniquement)."""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut modifier une session.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    session_entry = CampaignSession.query.filter_by(id=session_id, campaign_id=campaign.id).first()
    if not session_entry:
        flash('Session introuvable.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    scheduled_for_raw = request.form.get('scheduled_for', '').strip()
    try:
        new_scheduled_for = datetime.strptime(scheduled_for_raw, '%Y-%m-%dT%H:%M')
    except ValueError:
        flash('Format de date invalide.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    session_entry.scheduled_for = new_scheduled_for
    session_entry.is_cancelled = False
    session_entry.cancelled_at = None
    session_entry.reminder_sent_at = None
    db.session.commit()

    NotificationService.create_campaign_notification(
        campaign,
        title='Session modifiée',
        message=f'Le MJ a modifié une session : {new_scheduled_for.strftime("%d/%m/%Y à %Hh%M")}.',
        kind='campaign_session_updated',
        include_mj=False,
    )

    flash('Date de session mise à jour.', 'success')
    return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))


@bp.route('/<int:campaign_id>/sessions/<int:session_id>/cancel', methods=['POST'])
@login_required
def cancel_campaign_session(campaign_id, session_id):
    """Annuler une date de session (MJ uniquement)."""
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut annuler une session.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    session_entry = CampaignSession.query.filter_by(id=session_id, campaign_id=campaign.id).first()
    if not session_entry:
        flash('Session introuvable.', 'error')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    if session_entry.is_cancelled:
        flash('Cette session est déjà annulée.', 'info')
        return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))

    session_entry.is_cancelled = True
    session_entry.cancelled_at = datetime.utcnow()
    session_entry.reminder_sent_at = None
    db.session.commit()

    NotificationService.create_campaign_notification(
        campaign,
        title='Session annulée',
        message=f'Le MJ a annulé la session du {session_entry.scheduled_for.strftime("%d/%m/%Y à %Hh%M")}.',
        kind='campaign_session_cancelled',
        include_mj=False,
    )

    flash('Session annulée.', 'success')
    return redirect(url_for('campaign.view_campaign', campaign_id=campaign_id))


@bp.route('/<int:campaign_id>/activer-contexte', methods=['POST'])
@login_required
def activer_contexte_campagne(campaign_id):
    """Refonte lot 1 : poser la campagne active (sélecteur de navigation).

    Seule URL ajoutée par le lot 1. Contrôle d'accès identique à la fiche
    campagne ; redirige vers la page d'origine (next) ou la fiche campagne.
    """
    from app.utils.campaign_context import set_active_campaign

    campaign = set_active_campaign(g.current_user, campaign_id)
    if campaign is None:
        flash('Campagne non trouvée ou accès interdit.', 'error')
        return redirect(url_for('main.index'))
    next_url = request.form.get('next') or request.args.get('next') or ''
    if next_url.startswith('/') and not next_url.startswith('//'):
        return redirect(next_url)
    return redirect(url_for('campaign.view_campaign', campaign_id=campaign.id))
