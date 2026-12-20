# Migrated to app.web.routes
"""Routes principales."""
import re
import unicodedata

from flask import Blueprint, abort, redirect, render_template, session, g, request, url_for

from app.application.use_cases.campaign_service import CampaignService
from app.models import Combat, CharacterTemplate, Campaign, User
from app.models.story_arc import StoryArc
from app.models.episode import Episode
from app.utils import format_duration
from app.utils.decorators import login_required
from app.utils.spell_catalog import load_spell_catalog


bp = Blueprint('main', __name__)


def _slugify_spell_name(name):
    normalized = unicodedata.normalize('NFKD', name or '')
    ascii_name = normalized.encode('ascii', 'ignore').decode('ascii')
    lowered = ascii_name.lower()
    cleaned = re.sub(r'[^a-z0-9]+', '-', lowered).strip('-')
    return cleaned or 'sort'


def _build_campaign_summary(campaign):
    arcs = sorted(campaign.story_arcs, key=lambda arc: arc.order_index)
    current_arc = next((arc for arc in arcs if arc.status == 'en_cours'), None)
    if not current_arc:
        current_arc = next((arc for arc in arcs if arc.status == 'à_venir'), None)
    if not current_arc and arcs:
        current_arc = arcs[-1]

    latest_episode = (
        Episode.query.join(StoryArc, Episode.story_arc_id == StoryArc.id)
        .filter(StoryArc.campaign_id == campaign.id)
        .order_by(Episode.created_at.desc(), Episode.order_index.desc())
        .first()
    )

    return {
        'campaign': campaign,
        'current_arc': current_arc,
        'latest_episode': latest_episode,
    }


@bp.route('/')
def index():
    """Page d'accueil.

    Refonte lot 1 : les compteurs et les cartes affichés à un utilisateur
    connecté ne portent que sur SON périmètre (ses campagnes, ses PJ, les
    combats de ses campagnes). Les totaux de la plateforme ne sont montrés
    qu'aux visiteurs non connectés, et ils sont libellés comme tels dans le
    template. Avant ce correctif, l'accueil d'un utilisateur affichait les
    totaux de toute la plateforme et les combats de tous les utilisateurs.
    """
    user_is_connected = 'user_id' in session and g.get('current_user') is not None
    user_campaigns = []
    user_characters = []
    featured_campaign_summary = None
    mj_campaign_summaries = []

    if user_is_connected:
        user_campaigns = g.current_user.get_campaigns()
        # « Mes personnages » = les PJ de l'utilisateur (les PNJ vivent dans
        # leurs campagnes), plus récents d'abord.
        user_characters = (
            CharacterTemplate.query.filter_by(
                owner_id=g.current_user.id, is_active=True, character_type='PJ'
            )
            .order_by(CharacterTemplate.created_at.desc())
            .limit(8)
            .all()
        )

        campaign_ids = [campaign.id for campaign in user_campaigns]
        combats = (
            Combat.query.filter(Combat.campaign_id.in_(campaign_ids))
            .order_by(Combat.created_at.desc())
            .limit(6)
            .all()
            if campaign_ids else []
        )

        total_campaigns = len(user_campaigns)
        total_pj = (
            CharacterTemplate.query.filter_by(
                owner_id=g.current_user.id, is_active=True, character_type='PJ'
            ).count()
        )
        total_combats = (
            Combat.query.filter(Combat.campaign_id.in_(campaign_ids)).count()
            if campaign_ids else 0
        )
        # « Joueurs » = les personnes présentes aux tables de l'utilisateur
        # (MJ + membres de ses campagnes), pas les comptes de la plateforme.
        member_ids = {g.current_user.id}
        for campaign in user_campaigns:
            member_ids.add(campaign.mj_id)
            for membership in campaign.members:
                member_ids.add(membership.user_id)
        total_users = len(member_ids)
    else:
        combats = Combat.query.order_by(Combat.created_at.desc()).limit(6).all()
        total_combats = Combat.query.count()
        total_campaigns = Campaign.query.count()
        total_pj = CharacterTemplate.query.filter_by(character_type='PJ', is_active=True).count()
        total_users = User.query.count()

    combat_cards = []
    for combat in combats:
        duration = None
        if combat.start_time and combat.end_time:
            total_seconds = (combat.end_time - combat.start_time).total_seconds()
            duration = format_duration(total_seconds)

        combat_cards.append({
            "id": combat.id,
            "name": combat.name,
            "rounds": combat.round,
            "is_closed": combat.is_closed,
            "duration": duration,
            "deaths": len([c for c in combat.combatants if c.is_dead]),
        })

    if user_is_connected:

        if user_campaigns:
            featured_campaign = sorted(
                user_campaigns,
                key=lambda campaign: campaign.created_at,
                reverse=True,
            )[0]
            featured_campaign_summary = _build_campaign_summary(featured_campaign)

            mj_campaigns = [campaign for campaign in user_campaigns if campaign.mj_id == g.current_user.id]
            mj_campaign_summaries = [
                _build_campaign_summary(campaign)
                for campaign in sorted(mj_campaigns, key=lambda campaign: campaign.created_at, reverse=True)
            ]

    return render_template(
        'index.html',
        total_campaigns=total_campaigns,
        total_combats=total_combats,
        total_pj=total_pj,
        total_users=total_users,
        combat_cards=combat_cards,
        user_is_connected=user_is_connected,
        user_campaigns=user_campaigns,
        user_characters=user_characters,
        featured_campaign_summary=featured_campaign_summary,
        mj_campaign_summaries=mj_campaign_summaries,
    )


@bp.route('/public_campaigns')
def public_campaigns():
    """Lister les campagnes publiques."""
    campaigns = CampaignService.get_public_campaigns()
    return render_template('campaign/public_campaigns.html', public_campaigns=campaigns)


# --- Bibliothèque de sorts : pagination et filtres côté serveur (Lot 0) ---

SPELLS_PER_PAGE = 50

SPELL_FILTER_KEYS = (
    'name', 'school', 'level', 'casting_time', 'class', 'duration', 'concentration', 'ritual',
)

SPELL_CLASS_LABELS = {
    'artificer': 'Artificier',
    'bard': 'Barde',
    'cleric': 'Clerc',
    'druid': 'Druide',
    'fighter': 'Guerrier',
    'monk': 'Moine',
    'paladin': 'Paladin',
    'ranger': 'Rôdeur',
    'rogue': 'Roublard',
    'sorcerer': 'Ensorceleur',
    'warlock': 'Occultiste',
    'wizard': 'Magicien',
}


def _apply_spell_filters(spells, filters):
    """Appliquer les filtres de la bibliothèque (même sémantique que l'ancien filtrage client)."""
    name = filters['name'].lower()
    school = filters['school']
    level = filters['level']
    casting_time = filters['casting_time']
    class_name = filters['class'].lower()
    duration = filters['duration']
    concentration = filters['concentration']
    ritual = filters['ritual']

    def matches(spell):
        if name and name not in (spell.get('name') or '').lower():
            return False
        if school and spell.get('school') != school:
            return False
        if level and str(spell.get('level')) != level:
            return False
        if casting_time and spell.get('casting_time') != casting_time:
            return False
        if class_name and class_name not in [item.lower() for item in spell.get('classes') or []]:
            return False
        if duration and spell.get('duration') != duration:
            return False
        if concentration and spell.get('concentration') != concentration:
            return False
        if ritual and spell.get('ritual') != ritual:
            return False
        return True

    return [spell for spell in spells if matches(spell)]


def _spell_filter_options(spells):
    """Valeurs distinctes proposées dans les listes déroulantes des filtres."""
    def distinct(key):
        values = {
            str(spell.get(key) or '').strip()
            for spell in spells
            if str(spell.get(key) or '').strip()
        }
        return sorted(values, key=lambda value: value.lower())

    class_keys = sorted({
        item for spell in spells for item in spell.get('classes') or [] if item
    })

    return {
        'schools': distinct('school'),
        'casting_times': distinct('casting_time'),
        'durations': distinct('duration'),
        'classes': [
            {'value': key, 'label': SPELL_CLASS_LABELS.get(key, key)}
            for key in class_keys
        ],
        'levels': sorted({
            spell.get('level') for spell in spells if spell.get('level') is not None
        }),
    }


@bp.route('/bibliotheque-des-sorts')
def spell_library():
    """Bibliothèque publique de sorts : filtres en query string appliqués avant la pagination serveur.

    Mode favoris (?favoris=1) : les favoris vivent dans le localStorage du
    navigateur, le serveur ne peut pas les filtrer ; la page reçoit alors le
    catalogue complet et le filtrage se fait côté client (clé localStorage
    « spell_library_favorites », inchangée).
    """
    spells = sorted(load_spell_catalog(), key=lambda spell: spell.get('name', '').lower())

    if request.args.get('favoris') == '1':
        for spell in spells:
            spell['slug'] = _slugify_spell_name(spell.get('name', ''))
        return render_template('spell_library.html', spells=spells, page_mode='favorites')

    filters = {
        key: (request.args.get(key) or '').strip()
        for key in SPELL_FILTER_KEYS
    }
    filter_options = _spell_filter_options(spells)
    filtered = _apply_spell_filters(spells, filters)

    total = len(filtered)
    total_pages = max(1, (total + SPELLS_PER_PAGE - 1) // SPELLS_PER_PAGE)
    try:
        page = int(request.args.get('page', 1))
    except (TypeError, ValueError):
        page = 1
    page = min(max(page, 1), total_pages)

    start = (page - 1) * SPELLS_PER_PAGE
    page_spells = filtered[start:start + SPELLS_PER_PAGE]
    for spell in page_spells:
        spell['slug'] = _slugify_spell_name(spell.get('name', ''))

    return render_template(
        'spell_library.html',
        spells=page_spells,
        page_mode='library',
        filters=filters,
        filter_options=filter_options,
        pagination_args={key: value for key, value in filters.items() if value},
        pagination={
            'page': page,
            'total_pages': total_pages,
            'total': total,
            'per_page': SPELLS_PER_PAGE,
        },
    )


@bp.route('/mes-sorts')
@login_required
def favorite_spells():
    """Ancienne page « Mes sorts » : redirige vers la bibliothèque filtrée favoris.

    Conservée pour ne casser aucun lien existant (favoris navigateur,
    liens partagés) ; la fusion Sorts / Mes sorts du 2026-12-20 fait vivre
    les favoris dans la bibliothèque via ?favoris=1.
    """
    return redirect(url_for('main.spell_library', favoris=1))


@bp.route('/bibliotheque-des-sorts/<spell_slug>')
def spell_detail(spell_slug):
    """Détail d'un sort avec son contenu complet."""
    spell = next(
        (
            candidate for candidate in load_spell_catalog()
            if _slugify_spell_name(candidate.get('name', '')) == spell_slug
        ),
        None,
    )
    if spell is None:
        abort(404)
    return_to = request.args.get('return_to') or url_for('main.spell_library')
    return_label = request.args.get('return_label') or 'Retour à la bibliothèque'
    return render_template(
        'spell_detail.html',
        spell=spell,
        return_to=return_to,
        return_label=return_label,
    )


# ---------------------------------------------------------------------------
# Lot 5 — PWA : manifeste, service worker et page hors-ligne.
# L'intégration dans le <head> de base.html (lien manifeste, meta
# theme-color, script pwa_register.js) est faite séparément.
# ---------------------------------------------------------------------------


@bp.route('/manifest.webmanifest')
def pwa_manifest():
    """Manifeste d'installation PWA, servi en JSON avec le type MIME dédié."""
    from flask import jsonify

    manifest = {
        'name': 'ExalQuest',
        'short_name': 'ExalQuest',
        'lang': 'fr',
        'description': 'Aide de jeu Donjons & Dragons 2024 : campagnes, personnages, combats et bibliothèque de sorts.',
        'start_url': '/',
        'scope': '/',
        'display': 'standalone',
        'background_color': '#0f1127',
        'theme_color': '#fe2c9b',
        'icons': [
            {
                'src': '/icons/icon-192.png',
                'sizes': '192x192',
                'type': 'image/png',
            },
            {
                'src': '/icons/icon-512.png',
                'sizes': '512x512',
                'type': 'image/png',
            },
            {
                'src': '/icons/icon-maskable-512.png',
                'sizes': '512x512',
                'type': 'image/png',
                'purpose': 'maskable',
            },
        ],
    }
    response = jsonify(manifest)
    response.mimetype = 'application/manifest+json'
    return response


@bp.route('/sw.js')
def pwa_service_worker():
    """Servir le service worker à la racine pour qu'il contrôle tout le site."""
    from flask import current_app, send_from_directory

    response = send_from_directory(
        current_app.static_folder,
        'js/exalquest-sw.js',
        mimetype='application/javascript',
    )
    response.headers['Service-Worker-Allowed'] = '/'
    response.headers['Cache-Control'] = 'no-cache'
    return response


@bp.route('/offline')
def offline_page():
    """Page de repli affichée par le service worker quand le réseau est absent."""
    return render_template('offline.html')


@bp.route('/icons/icon-<int:size>.png')
def pwa_icon(size):
    """Icônes PWA générées par Pillow (aucun binaire dans le dépôt)."""
    from flask import Response

    if size not in (192, 512):
        abort(404)
    from app.utils.pwa_icons import render_icon

    response = Response(render_icon(size), mimetype='image/png')
    response.headers['Cache-Control'] = 'public, max-age=604800'
    return response


@bp.route('/icons/icon-maskable-512.png')
def pwa_icon_maskable():
    """Variante maskable (zone de sécurité) de l'icône 512."""
    from flask import Response

    from app.utils.pwa_icons import render_icon

    response = Response(render_icon(512, maskable=True), mimetype='image/png')
    response.headers['Cache-Control'] = 'public, max-age=604800'
    return response
