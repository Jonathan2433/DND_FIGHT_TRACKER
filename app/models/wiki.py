"""Lot F (2026-12-22) — Wiki « second cerveau ».

Deux supports :
- les personnages (PJ/PNJ/Boss) restent des CharacterTemplate, qui
  reçoivent les champs wiki prévu / avéré / fils ouverts (+ secret MJ
  et pin de carte) via migration — aucune entité dupliquée, l'historique
  lié est préservé ;
- les autres entités d'univers (lieu, faction, objet, événement) vivent
  dans la table générique WikiEntity ci-dessous.

WikiUpdateProposal : le résumé de session PROPOSE des mises à jour de
fiches (F4) ; rien n'est écrit sur une fiche sans validation du MJ.
"""
from datetime import datetime

from app.extensions import db

WIKI_ENTITY_TYPES = ('lieu', 'faction', 'objet', 'evenement')
WIKI_FIELDS = ('wiki_prevu', 'wiki_avere', 'wiki_fils_ouverts')


class WikiEntity(db.Model):
    """Entité d'univers non-personnage (lieu, faction, objet, événement)."""
    __tablename__ = 'wiki_entity'

    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey('campaign.id'), nullable=False, index=True)
    entity_type = db.Column(db.String(20), nullable=False)  # lieu|faction|objet|evenement
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)

    # Second cerveau : ce que le MJ a prévu / ce qui s'est vraiment
    # passé / les questions encore ouvertes.
    wiki_prevu = db.Column(db.Text)
    wiki_avere = db.Column(db.Text)
    wiki_fils_ouverts = db.Column(db.Text)
    # Secret MJ : jamais exposé aux joueurs (filtrage côté routes/service).
    mj_secret = db.Column(db.Text)

    # Pin de carte (F3) : position en % de l'image de la carte nommée,
    # masquable par le MJ (pin_visible_players = False).
    map_label = db.Column(db.String(150))
    map_pin_x = db.Column(db.Float)
    map_pin_y = db.Column(db.Float)
    pin_visible_players = db.Column(db.Boolean, default=True, nullable=False)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    campaign = db.relationship('Campaign', backref=db.backref('wiki_entities', lazy=True))

    def __repr__(self):
        return f'<WikiEntity {self.entity_type}:{self.name}>'


class WikiUpdateProposal(db.Model):
    """Mise à jour de fiche proposée (par un résumé de session), en
    attente de validation MJ. status : pending | accepted | rejected."""
    __tablename__ = 'wiki_update_proposal'

    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey('campaign.id'), nullable=False, index=True)
    episode_id = db.Column(db.Integer, db.ForeignKey('episode.id'), nullable=True)
    entity_kind = db.Column(db.String(20), nullable=False)  # character | wiki
    entity_id = db.Column(db.Integer, nullable=False)
    field = db.Column(db.String(30), nullable=False, default='wiki_avere')
    proposed_text = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pending')
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    decided_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    decided_at = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return f'<WikiUpdateProposal {self.entity_kind}:{self.entity_id} {self.status}>'
