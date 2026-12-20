"""Routes pour la gestion des episodes."""
from flask import Blueprint, render_template, request, redirect, url_for, flash, g

from app.application.use_cases.campaign_service import CampaignService
from app.application.use_cases.episode_email_service import EpisodeEmailService, EpisodeEmailServiceError
from app.application.use_cases.episode_service import EpisodeService
from app.application.use_cases.episode_summary_service import (
    EpisodeSummaryAccessError,
    EpisodeSummaryAlreadyRunningError,
    EpisodeSummaryGenerationError,
    EpisodeSummaryService,
)
from flask import current_app, jsonify

from app.application.use_cases.voice_debrief_service import (
    VoiceDebriefAccessError,
    VoiceDebriefAlreadyRunningError,
    VoiceDebriefError,
    VoiceDebriefService,
)
from app.models.episode import Episode, EpisodeVoiceDebrief
from app.utils.decorators import login_required


bp = Blueprint('episode', __name__, url_prefix='/episode')


@bp.route('/arc/<int:arc_id>/create', methods=['POST'])
@login_required
def create_episode(arc_id):
    """Creer un episode (MJ uniquement)."""
    from app.models.story_arc import StoryArc

    arc = StoryArc.query.get_or_404(arc_id)
    campaign = CampaignService.get_campaign_with_access_check(arc.campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut creer un episode.', 'error')
        return redirect(url_for('story_arc.view_arc', arc_id=arc_id))

    title = request.form.get('title', '').strip()
    summary_shared = request.form.get('summary_shared', '').strip()
    if not title:
        flash('Le titre de l\'episode est obligatoire.', 'error')
        return redirect(url_for('story_arc.view_arc', arc_id=arc_id))

    episode = EpisodeService.create_episode(arc.id, title, summary_shared)
    flash(f'Episode "{episode.title}" cree avec succes.', 'success')
    return redirect(url_for('episode.view_episode', episode_id=episode.id))


@bp.route('/<int:episode_id>')
@login_required
def view_episode(episode_id):
    """Afficher un episode et ses notes."""
    episode = Episode.query.get_or_404(episode_id)
    arc = episode.story_arc
    campaign = CampaignService.get_campaign_with_access_check(arc.campaign_id, g.current_user.id)

    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))

    my_note = EpisodeService.get_or_create_user_note(episode.id, g.current_user.id)
    shared_notes = EpisodeService.list_shared_notes(episode.id)
    is_mj = g.current_user.is_mj_of(campaign)
    voice_debriefs = episode.voice_debriefs if is_mj else []

    return render_template(
        'episode/view_episode.html',
        episode=episode,
        arc=arc,
        campaign=campaign,
        my_note=my_note,
        shared_notes=shared_notes,
        is_mj=is_mj,
        voice_debriefs=voice_debriefs,
        stt_enabled=bool(current_app.config.get('STT_BASE_URL')),
    )


@bp.route('/<int:episode_id>/edit', methods=['POST'])
@login_required
def update_episode(episode_id):
    """Modifier le titre et le resume partage de l'episode (MJ uniquement)."""
    episode = Episode.query.get_or_404(episode_id)
    campaign = CampaignService.get_campaign_with_access_check(episode.story_arc.campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut modifier cet episode.', 'error')
        return redirect(url_for('episode.view_episode', episode_id=episode_id))

    title = request.form.get('title', '').strip()
    if not title:
        flash("Le titre de l'episode est obligatoire.", 'error')
        return redirect(url_for('episode.view_episode', episode_id=episode_id))

    summary_shared = request.form.get('summary_shared', '').strip()
    EpisodeService.update_episode(episode_id, title, summary_shared)
    flash('Episode mis a jour.', 'success')
    return redirect(url_for('episode.view_episode', episode_id=episode_id))


@bp.route('/<int:episode_id>/shared_summary', methods=['POST'])
@login_required
def update_shared_summary(episode_id):
    """Modifier le resume partage de l'episode (MJ uniquement)."""
    episode = Episode.query.get_or_404(episode_id)
    campaign = CampaignService.get_campaign_with_access_check(episode.story_arc.campaign_id, g.current_user.id)

    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut modifier le resume partage.', 'error')
        return redirect(url_for('episode.view_episode', episode_id=episode_id))

    summary_shared = request.form.get('summary_shared', '').strip()
    EpisodeService.update_shared_summary(episode_id, summary_shared)
    flash('Resume partage mis a jour.', 'success')
    return redirect(url_for('episode.view_episode', episode_id=episode_id))


@bp.route('/<int:episode_id>/my_notes', methods=['POST'])
@login_required
def update_my_notes(episode_id):
    """Modifier la note partagee de l'utilisateur courant."""
    episode = Episode.query.get_or_404(episode_id)
    campaign = CampaignService.get_campaign_with_access_check(episode.story_arc.campaign_id, g.current_user.id)

    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))

    notes = request.form.get('notes', '').strip()
    EpisodeService.update_user_note(episode_id, g.current_user.id, notes)
    flash('Votre note partagee a ete enregistree.', 'success')
    return redirect(url_for('episode.view_episode', episode_id=episode_id))


@bp.route('/<int:episode_id>/my_private_notes', methods=['POST'])
@login_required
def update_my_private_notes(episode_id):
    """Modifier la note privee de l'utilisateur courant."""
    episode = Episode.query.get_or_404(episode_id)
    campaign = CampaignService.get_campaign_with_access_check(episode.story_arc.campaign_id, g.current_user.id)

    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))

    private_notes = request.form.get('private_notes', '').strip()
    EpisodeService.update_user_private_note(episode_id, g.current_user.id, private_notes)
    flash('Votre note privee a ete enregistree.', 'success')
    return redirect(url_for('episode.view_episode', episode_id=episode_id))


@bp.route('/<int:episode_id>/summary/generate', methods=['POST'])
@login_required
def generate_episode_summary(episode_id):
    """Lancer la generation du resume public de l'episode en arriere-plan (MJ uniquement)."""
    episode = Episode.query.get_or_404(episode_id)
    campaign = CampaignService.get_campaign_with_access_check(episode.story_arc.campaign_id, g.current_user.id)
    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))

    send_email = (request.form.get('send_email') or '').lower() in {'1', 'true', 'on', 'yes'}
    force_email = (request.form.get('force_email') or '').lower() in {'1', 'true', 'on', 'yes'}
    force_regenerate = (request.form.get('force_regenerate') or '').lower() in {'1', 'true', 'on', 'yes'}

    try:
        EpisodeSummaryService.enqueue_public_summary_generation(
            episode_id=episode_id,
            triggered_by_user_id=g.current_user.id,
            send_email=send_email,
            force_email=force_email,
            force_regenerate=force_regenerate,
        )
        flash(
            'La generation du resume a ete lancee. Vous serez notifie a la fin du traitement.',
            'info',
        )

    except EpisodeSummaryAlreadyRunningError as exc:
        flash(str(exc), 'warning')
    except EpisodeSummaryAccessError as exc:
        flash(str(exc), 'error')
    except EpisodeSummaryGenerationError as exc:
        flash(str(exc), 'error')

    return redirect(url_for('episode.view_episode', episode_id=episode_id))


@bp.route('/<int:episode_id>/summary/send-email', methods=['POST'])
@login_required
def send_episode_summary_email(episode_id):
    """Envoyer (ou renvoyer) le resume deja genere par email (MJ uniquement)."""
    episode = Episode.query.get_or_404(episode_id)
    campaign = CampaignService.get_campaign_with_access_check(episode.story_arc.campaign_id, g.current_user.id)
    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))

    force_email = (request.form.get('force_email') or '').lower() in {'1', 'true', 'on', 'yes'}

    try:
        EpisodeSummaryService._assert_can_manage_summary(g.current_user, campaign)
        source_payload = EpisodeSummaryService.build_public_source_payload(episode)
        source_hash = EpisodeSummaryService.compute_source_hash(source_payload)
        result = EpisodeEmailService.send_episode_summary_email(
            episode=episode,
            source_hash=source_hash,
            force=force_email,
        )

        if result.get('sent'):
            flash(f"Resume envoye par email ({result.get('recipient_count', 0)} destinataires).", 'success')
        else:
            flash('Email non renvoye: ce resume a deja ete diffuse.', 'info')

    except EpisodeSummaryAccessError as exc:
        flash(str(exc), 'error')
    except EpisodeEmailServiceError as exc:
        flash(str(exc), 'error')

    return redirect(url_for('episode.view_episode', episode_id=episode_id))


def _get_debrief_for_mj(episode_id, debrief_id):
    """Charger un debrief en verifiant l'acces MJ a l'episode."""
    episode = Episode.query.get_or_404(episode_id)
    campaign = CampaignService.get_campaign_with_access_check(episode.story_arc.campaign_id, g.current_user.id)
    if not campaign:
        return None, None, None
    debrief = EpisodeVoiceDebrief.query.filter_by(id=debrief_id, episode_id=episode.id).first_or_404()
    return episode, campaign, debrief


@bp.route('/<int:episode_id>/debrief/upload', methods=['POST'])
@login_required
def upload_voice_debrief(episode_id):
    """Deposer un audio de debrief (fichier ou enregistrement navigateur), MJ uniquement."""
    episode = Episode.query.get_or_404(episode_id)
    campaign = CampaignService.get_campaign_with_access_check(episode.story_arc.campaign_id, g.current_user.id)
    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))

    file_storage = request.files.get('audio')
    if not file_storage or not file_storage.filename:
        flash('Aucun fichier audio recu.', 'error')
        return redirect(url_for('episode.view_episode', episode_id=episode_id))

    try:
        debrief = VoiceDebriefService.create_debrief(episode, g.current_user, file_storage)
        VoiceDebriefService.enqueue_processing(debrief.id)
        flash('Debrief recu : transcription et structuration en cours. Vous serez notifie quand le brouillon sera pret.', 'info')
    except VoiceDebriefAlreadyRunningError as exc:
        flash(str(exc), 'warning')
    except (VoiceDebriefAccessError, VoiceDebriefError) as exc:
        flash(str(exc), 'error')

    return redirect(url_for('episode.view_episode', episode_id=episode_id))


@bp.route('/<int:episode_id>/debrief/<int:debrief_id>/status')
@login_required
def voice_debrief_status(episode_id, debrief_id):
    """Statut JSON d'un debrief (utilise par le rafraichissement de la page)."""
    episode, campaign, debrief = _get_debrief_for_mj(episode_id, debrief_id)
    if not campaign:
        return jsonify({'error': 'forbidden'}), 403
    try:
        VoiceDebriefService.assert_can_manage(g.current_user, campaign)
    except VoiceDebriefAccessError:
        return jsonify({'error': 'forbidden'}), 403
    return jsonify({
        'id': debrief.id,
        'status': debrief.status,
        'error': debrief.error,
        'has_draft': bool(debrief.draft_summary),
    })


@bp.route('/<int:episode_id>/debrief/<int:debrief_id>/retry', methods=['POST'])
@login_required
def retry_voice_debrief(episode_id, debrief_id):
    """Relancer le traitement d'un debrief en echec (audio conserve)."""
    episode, campaign, debrief = _get_debrief_for_mj(episode_id, debrief_id)
    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))
    try:
        VoiceDebriefService.retry_processing(debrief, g.current_user)
        VoiceDebriefService.enqueue_processing(debrief.id)
        flash('Traitement du debrief relance.', 'info')
    except (VoiceDebriefAccessError, VoiceDebriefError) as exc:
        flash(str(exc), 'error')
    return redirect(url_for('episode.view_episode', episode_id=episode_id))


@bp.route('/<int:episode_id>/debrief/<int:debrief_id>/save', methods=['POST'])
@login_required
def save_voice_debrief(episode_id, debrief_id):
    """Valider le brouillon : il devient le resume partage de l'episode."""
    episode, campaign, debrief = _get_debrief_for_mj(episode_id, debrief_id)
    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))
    try:
        VoiceDebriefService.save_as_episode_summary(debrief, g.current_user, request.form.get('final_text', ''))
        flash('Brouillon valide : il est devenu le resume partage de l\'episode.', 'success')
    except (VoiceDebriefAccessError, VoiceDebriefError) as exc:
        flash(str(exc), 'error')
    return redirect(url_for('episode.view_episode', episode_id=episode_id))


@bp.route('/<int:episode_id>/debrief/<int:debrief_id>/discard', methods=['POST'])
@login_required
def discard_voice_debrief(episode_id, debrief_id):
    """Supprimer un debrief et son audio restant eventuel."""
    episode, campaign, debrief = _get_debrief_for_mj(episode_id, debrief_id)
    if not campaign:
        flash('Acces interdit a cet episode.', 'error')
        return redirect(url_for('main.index'))
    try:
        VoiceDebriefService.discard(debrief, g.current_user)
        flash('Debrief supprime.', 'info')
    except (VoiceDebriefAccessError, VoiceDebriefError) as exc:
        flash(str(exc), 'error')
    return redirect(url_for('episode.view_episode', episode_id=episode_id))
