"""Lot F (2026-12-22) — Service du wiki « second cerveau ».

- F1 : champs prévu / avéré / fils ouverts sur personnages
  (CharacterTemplate) et entités génériques (WikiEntity).
- F2 : @-mentions dans les textes, liens profonds, backlinks
  automatiques (qui parle de moi ?).
- F3 : pins de carte — la visibilité joueur est filtrée ICI :
  un pin masqué par le MJ (pin_visible_players=False) n'est jamais
  renvoyé à un non-MJ ; le secret MJ non plus.
- F4 : propositions de mise à jour depuis un résumé de session —
  rien n'est écrit sur une fiche sans validation MJ (accept/reject).
"""
from __future__ import annotations

import re
from datetime import datetime

from app.extensions import db
from app.models.character import CharacterTemplate
from app.models.wiki import WikiEntity, WikiUpdateProposal

MENTION_RE = re.compile(r'@([\wÀ-ÿ\'\- ]+?)(?=[.,;:!?\)\]\n]| @|$)')
_TEXT_FIELDS = ('description', 'wiki_prevu', 'wiki_avere', 'wiki_fils_ouverts',
                'background_story', 'notes')


class WikiService:
    """Accès unifié aux entités du wiki d'une campagne."""

    # ---------------- inventaire ----------------
    @staticmethod
    def list_entities(campaign_id):
        """Retourne [{'kind','id','type','name', ...}] pour la campagne."""
        entities = []
        characters = (CharacterTemplate.query
                      .filter_by(campaign_id=campaign_id)
                      .order_by(CharacterTemplate.name.asc()).all())
        for c in characters:
            entities.append({
                'kind': 'character', 'id': c.id,
                'type': c.character_type or 'PJ', 'name': c.name, 'obj': c,
            })
        for e in (WikiEntity.query.filter_by(campaign_id=campaign_id)
                  .order_by(WikiEntity.name.asc()).all()):
            entities.append({
                'kind': 'wiki', 'id': e.id,
                'type': e.entity_type, 'name': e.name, 'obj': e,
            })
        return entities

    @staticmethod
    def get_entity(campaign_id, kind, entity_id):
        if kind == 'character':
            return CharacterTemplate.query.filter_by(
                id=entity_id, campaign_id=campaign_id).first()
        return WikiEntity.query.filter_by(
            id=entity_id, campaign_id=campaign_id).first()

    @staticmethod
    def deep_link(kind, entity_id, campaign_id):
        """Lien profond stable vers la fiche wiki."""
        return f'/wiki/campaign/{campaign_id}/entity/{kind}/{entity_id}'

    # ---------------- mentions & backlinks (F2) ----------------
    @staticmethod
    def extract_mentions(text):
        """Noms mentionnés sous la forme @Nom dans un texte."""
        if not text:
            return []
        return [m.group(1).strip() for m in MENTION_RE.finditer(text)
                if m.group(1).strip()]

    @staticmethod
    def resolve_mentions(campaign_id, text):
        """Résout les @-mentions vers les entités de la campagne.

        Plutôt qu'une expression régulière fragile sur les noms
        composés (« Forge des Sorts »), on cherche directement
        « @<nom d'entité> » dans le texte, noms les plus longs d'abord.
        """
        if not text:
            return []
        lowered = text.lower()
        resolved = []
        entities = sorted(WikiService.list_entities(campaign_id),
                          key=lambda e: len(e['name']), reverse=True)
        for ent in entities:
            if f"@{ent['name'].strip().lower()}" in lowered:
                resolved.append({
                    'name': ent['name'], 'kind': ent['kind'], 'id': ent['id'],
                    'type': ent['type'],
                    'url': WikiService.deep_link(ent['kind'], ent['id'], campaign_id),
                })
        return resolved

    @staticmethod
    def _entity_texts(obj):
        return [getattr(obj, field, None) or '' for field in _TEXT_FIELDS
                if hasattr(obj, field)]

    @staticmethod
    def backlinks(campaign_id, target_name):
        """Entités dont les textes mentionnent @target_name (ou le nom
        tel quel) — calculées à la volée, toujours à jour."""
        if not target_name:
            return []
        needle = target_name.strip().lower()
        results = []
        for ent in WikiService.list_entities(campaign_id):
            if ent['name'].strip().lower() == needle:
                continue
            haystack = '\n'.join(WikiService._entity_texts(ent['obj'])).lower()
            if f'@{needle}' in haystack or needle in haystack:
                results.append({
                    'kind': ent['kind'], 'id': ent['id'], 'name': ent['name'],
                    'type': ent['type'],
                    'url': WikiService.deep_link(ent['kind'], ent['id'], campaign_id),
                })
        return results

    # ---------------- pins & secrets (F3) ----------------
    @staticmethod
    def visible_pin(entity_obj, is_mj):
        """Pin de carte filtré selon le rôle : masqué MJ = invisible
        pour les joueurs ; coordonnées en % de l'image de la carte."""
        if getattr(entity_obj, 'map_pin_x', None) is None:
            return None
        if not is_mj and not getattr(entity_obj, 'pin_visible_players', True):
            return None
        return {
            'map_label': getattr(entity_obj, 'map_label', None),
            'x': entity_obj.map_pin_x,
            'y': entity_obj.map_pin_y,
            'visible_players': bool(getattr(entity_obj, 'pin_visible_players', True)),
        }

    @staticmethod
    def public_view(entity_obj, is_mj):
        """Vue d'une entité expurgée des secrets pour les non-MJ."""
        view = {
            'name': entity_obj.name,
            'wiki_prevu': getattr(entity_obj, 'wiki_prevu', None),
            'wiki_avere': getattr(entity_obj, 'wiki_avere', None),
            'wiki_fils_ouverts': getattr(entity_obj, 'wiki_fils_ouverts', None),
            'pin': WikiService.visible_pin(entity_obj, is_mj),
        }
        if is_mj:
            view['mj_secret'] = (getattr(entity_obj, 'mj_secret', None)
                                 or getattr(entity_obj, 'wiki_mj_secret', None))
        return view

    # ---------------- propositions depuis un résumé (F4) ----------------
    @staticmethod
    def propose_updates_from_summary(campaign_id, summary_text, episode_id=None,
                                     created_by_user_id=None):
        """Pour chaque entité nommée dans le résumé, propose d'ajouter
        l'extrait la concernant à son champ « avéré ». Aucune écriture
        directe : tout passe par WikiUpdateProposal (validation MJ)."""
        if not summary_text:
            return []
        proposals = []
        sentences = re.split(r'(?<=[.!?])\s+', summary_text)
        for ent in WikiService.list_entities(campaign_id):
            name = ent['name'].strip()
            if not name:
                continue
            excerpt = ' '.join(s for s in sentences if name.lower() in s.lower())
            if not excerpt:
                continue
            proposal = WikiUpdateProposal(
                campaign_id=campaign_id,
                episode_id=episode_id,
                entity_kind=ent['kind'],
                entity_id=ent['id'],
                field='wiki_avere',
                proposed_text=excerpt.strip(),
                status='pending',
                created_by_user_id=created_by_user_id,
            )
            db.session.add(proposal)
            proposals.append(proposal)
        if proposals:
            db.session.commit()
        return proposals

    @staticmethod
    def decide_proposal(proposal_id, accept, decided_by_user_id):
        """Validation MJ : accept = le texte est AJOUTÉ au champ visé
        (historique préservé, jamais d'écrasement) ; reject = rien."""
        proposal = WikiUpdateProposal.query.get(proposal_id)
        if not proposal or proposal.status != 'pending':
            return None
        proposal.status = 'accepted' if accept else 'rejected'
        proposal.decided_by_user_id = decided_by_user_id
        proposal.decided_at = datetime.utcnow()
        if accept:
            target = WikiService.get_entity(
                proposal.campaign_id, proposal.entity_kind, proposal.entity_id)
            if target is not None:
                current = getattr(target, proposal.field, None) or ''
                separator = '\n' if current else ''
                setattr(target, proposal.field,
                        f'{current}{separator}{proposal.proposed_text}')
        db.session.commit()
        return proposal
