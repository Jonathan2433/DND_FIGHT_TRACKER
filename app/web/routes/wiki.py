"""Lot F (2026-12-22) — Routes du wiki « second cerveau ».

Hub par campagne : liste des entités (personnages + lieux/factions/
objets/événements), fiche avec prévu / avéré / fils ouverts, secret MJ
(MJ uniquement), pin de carte, backlinks, @-mentions, et validation
MJ des mises à jour proposées par les résumés de session (F4).
"""
from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, url_for

from app.application.use_cases.campaign_service import CampaignService
from app.application.use_cases.wiki_service import WikiService
from app.extensions import db
from app.models.wiki import WIKI_ENTITY_TYPES, WikiEntity, WikiUpdateProposal
from app.utils.decorators import login_required

bp = Blueprint('wiki', __name__, url_prefix='/wiki')


def _campaign_or_redirect(campaign_id):
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, g.current_user.id)
    return campaign


@bp.route('/campaign/<int:campaign_id>')
@login_required
def hub(campaign_id):
    campaign = _campaign_or_redirect(campaign_id)
    if not campaign:
        flash('Accès refusé à cette campagne.', 'error')
        return redirect(url_for('campaign.list_campaigns'))
    is_mj = g.current_user.is_mj_of(campaign)
    entities = WikiService.list_entities(campaign_id)
    proposals = []
    if is_mj:
        proposals = (WikiUpdateProposal.query
                     .filter_by(campaign_id=campaign_id, status='pending')
                     .order_by(WikiUpdateProposal.created_at.asc()).all())
    return render_template('wiki/hub.html', campaign=campaign, is_mj=is_mj,
                           entities=entities, proposals=proposals)


@bp.route('/campaign/<int:campaign_id>/entity/<kind>/<int:entity_id>', methods=['GET', 'POST'])
@login_required
def entity(campaign_id, kind, entity_id):
    campaign = _campaign_or_redirect(campaign_id)
    if not campaign:
        flash('Accès refusé à cette campagne.', 'error')
        return redirect(url_for('campaign.list_campaigns'))
    if kind not in ('character', 'wiki'):
        return redirect(url_for('wiki.hub', campaign_id=campaign_id))
    obj = WikiService.get_entity(campaign_id, kind, entity_id)
    if obj is None:
        flash('Entité introuvable.', 'error')
        return redirect(url_for('wiki.hub', campaign_id=campaign_id))
    is_mj = g.current_user.is_mj_of(campaign)
    can_edit = is_mj or (kind == 'character' and obj.owner_id == g.current_user.id)

    if request.method == 'POST':
        if not can_edit:
            flash('Modification non autorisée.', 'error')
            return redirect(url_for('wiki.entity', campaign_id=campaign_id, kind=kind, entity_id=entity_id))
        obj.wiki_prevu = request.form.get('wiki_prevu', '')
        obj.wiki_avere = request.form.get('wiki_avere', '')
        obj.wiki_fils_ouverts = request.form.get('wiki_fils_ouverts', '')
        if is_mj:
            # Secret et pin : MJ uniquement.
            if kind == 'wiki':
                obj.mj_secret = request.form.get('mj_secret', '')
            else:
                obj.wiki_mj_secret = request.form.get('mj_secret', '')
            obj.map_label = request.form.get('map_label', '') or None
            for field in ('map_pin_x', 'map_pin_y'):
                raw = request.form.get(field, '')
                setattr(obj, field, float(raw) if raw not in ('', None) else None)
            obj.pin_visible_players = bool(request.form.get('pin_visible_players'))
        db.session.commit()
        flash('Fiche wiki mise à jour.', 'success')
        return redirect(url_for('wiki.entity', campaign_id=campaign_id, kind=kind, entity_id=entity_id))

    view = WikiService.public_view(obj, is_mj)
    backlinks = WikiService.backlinks(campaign_id, obj.name)
    mentions = []
    for text in (view.get('wiki_prevu'), view.get('wiki_avere'), view.get('wiki_fils_ouverts')):
        mentions.extend(WikiService.resolve_mentions(campaign_id, text))
    return render_template('wiki/entity.html', campaign=campaign, is_mj=is_mj,
                           can_edit=can_edit, kind=kind, obj=obj, view=view,
                           backlinks=backlinks, mentions=mentions)


@bp.route('/campaign/<int:campaign_id>/create', methods=['POST'])
@login_required
def create_entity(campaign_id):
    campaign = _campaign_or_redirect(campaign_id)
    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut créer une entité du wiki.', 'error')
        return redirect(url_for('wiki.hub', campaign_id=campaign_id))
    entity_type = request.form.get('entity_type', 'lieu')
    name = (request.form.get('name') or '').strip()
    if entity_type not in WIKI_ENTITY_TYPES or not name:
        flash('Type ou nom invalide.', 'error')
        return redirect(url_for('wiki.hub', campaign_id=campaign_id))
    entity_obj = WikiEntity(campaign_id=campaign_id, entity_type=entity_type,
                            name=name, description=request.form.get('description', ''),
                            created_by_user_id=g.current_user.id)
    db.session.add(entity_obj)
    db.session.commit()
    return redirect(url_for('wiki.entity', campaign_id=campaign_id, kind='wiki', entity_id=entity_obj.id))


@bp.route('/campaign/<int:campaign_id>/propose-from-summary', methods=['POST'])
@login_required
def propose_from_summary(campaign_id):
    """F4 : génère les propositions de mise à jour depuis le résumé
    public d'un épisode (ou un texte collé). Validation MJ ensuite."""
    campaign = _campaign_or_redirect(campaign_id)
    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut lancer cette action.', 'error')
        return redirect(url_for('wiki.hub', campaign_id=campaign_id))
    summary_text = request.form.get('summary_text', '')
    episode_id = request.form.get('episode_id', type=int)
    if episode_id:
        from app.models.episode import Episode
        episode = Episode.query.get(episode_id)
        if episode is not None:
            summary_text = episode.summary_public or summary_text
    proposals = WikiService.propose_updates_from_summary(
        campaign_id, summary_text, episode_id=episode_id,
        created_by_user_id=g.current_user.id)
    flash(f'{len(proposals)} proposition(s) de mise à jour créée(s), en attente de validation.', 'success')
    return redirect(url_for('wiki.hub', campaign_id=campaign_id))


@bp.route('/proposal/<int:proposal_id>/decide', methods=['POST'])
@login_required
def decide_proposal(proposal_id):
    proposal = WikiUpdateProposal.query.get_or_404(proposal_id)
    campaign = _campaign_or_redirect(proposal.campaign_id)
    if not campaign or not g.current_user.is_mj_of(campaign):
        flash('Seul le MJ peut valider les propositions.', 'error')
        return redirect(url_for('wiki.hub', campaign_id=proposal.campaign_id))
    accept = request.form.get('decision') == 'accept'
    WikiService.decide_proposal(proposal_id, accept, g.current_user.id)
    flash('Proposition acceptée et fiche mise à jour.' if accept else 'Proposition rejetée.', 'success')
    return redirect(url_for('wiki.hub', campaign_id=proposal.campaign_id))


@bp.route('/campaign/<int:campaign_id>/api/entities')
@login_required
def api_entities(campaign_id):
    """Vue JSON expurgée (jamais de secret MJ pour un non-MJ)."""
    campaign = _campaign_or_redirect(campaign_id)
    if not campaign:
        return jsonify({'error': 'forbidden'}), 403
    is_mj = g.current_user.is_mj_of(campaign)
    out = []
    for ent in WikiService.list_entities(campaign_id):
        view = WikiService.public_view(ent['obj'], is_mj)
        view.update({'kind': ent['kind'], 'id': ent['id'], 'type': ent['type'],
                     'url': WikiService.deep_link(ent['kind'], ent['id'], campaign_id)})
        out.append(view)
    return jsonify({'entities': out})
