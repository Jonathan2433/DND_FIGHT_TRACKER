"""Modèles liés au combat"""
from datetime import datetime
import re
from app.extensions import db


class Combat(db.Model):
    """Modèle pour un combat D&D"""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    round = db.Column(db.Integer, default=1)
    current_turn = db.Column(db.Integer, default=0)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_closed = db.Column(db.Boolean, default=False)

    campaign_id = db.Column(db.Integer, db.ForeignKey('campaign.id'), nullable=False)
    story_arc_id = db.Column(db.Integer, db.ForeignKey('story_arc.id'), nullable=False)
    episode_id = db.Column(db.Integer, db.ForeignKey('episode.id'), nullable=False)

    # Relations
    combatants = db.relationship('Combatant', backref='combat', cascade="all, delete")
    campaign = db.relationship('Campaign', backref=db.backref('combats', lazy=True))
    story_arc = db.relationship('StoryArc', backref=db.backref('combats', lazy=True))
    episode = db.relationship('Episode', backref=db.backref('combats', lazy=True))


    # Gestion du temps
    start_time = db.Column(db.DateTime, nullable=True)
    end_time = db.Column(db.DateTime, nullable=True)
    current_turn_start = db.Column(db.DateTime, nullable=True)
    current_round_start = db.Column(db.DateTime, nullable=True)
    has_started = db.Column(db.Boolean, default=False)

    # Battle map
    battlemap_media_filename = db.Column(db.String(255), nullable=True)
    battlemap_media_type = db.Column(db.String(20), nullable=True)  # image | video
    battlemap_tokens_json = db.Column(db.Text, nullable=True)
    # Lot C (2026-12-22) : grille en nombre de colonnes de la carte
    # (NULL = défaut moteur) et version du système de coordonnées des
    # tokens : 1 = % du plateau (legacy), 2 = % de l'image (lot C).
    battlemap_grid_cols = db.Column(db.Integer, nullable=True)
    battlemap_coords_version = db.Column(db.Integer, nullable=False, default=1, server_default='1')


class Combatant(db.Model):
    """Modèle pour un combattant dans un combat"""
    id = db.Column(db.Integer, primary_key=True)
    combat_id = db.Column(db.Integer, db.ForeignKey('combat.id'), nullable=False)
    character_template_id = db.Column(db.Integer, db.ForeignKey('character_template.id'), nullable=True)

    # Informations de base
    name = db.Column(db.String(100), nullable=False)
    type = db.Column(db.String(50))  # PJ, Ennemi, Boss, Neutre

    # Points de vie
    hp_max = db.Column(db.Integer, nullable=False)
    hp_current = db.Column(db.Integer, nullable=False)
    temp_hp = db.Column(db.Integer, default=0)

    # Combat
    initiative = db.Column(db.Integer, nullable=False)
    ac_base = db.Column(db.Integer, nullable=False)
    ac_bonus = db.Column(db.Integer, default=0)

    # États
    conditions = db.Column(db.String(255))
    is_dead = db.Column(db.Boolean, default=False)
    has_fled = db.Column(db.Boolean, default=False)
    is_hidden = db.Column(db.Boolean, default=False)

    # Groupes
    group_id = db.Column(db.Integer, nullable=True)
    is_group = db.Column(db.Boolean, default=False)
    group_name = db.Column(db.String(100), nullable=True)

    # Divers
    notes = db.Column(db.Text)
    character_template = db.relationship('CharacterTemplate', backref=db.backref('combat_instances', lazy=True))

    @property
    def ac_total(self):
        """Calcul de la CA totale (base + bonus)"""
        return self.ac_base + (self.ac_bonus or 0)

    @property
    def token_label(self):
        """Libellé court affiché sur le token (ex: GO1, GO2)."""
        raw_name = (self.name or '').strip()
        if not raw_name:
            return '??'

        match = re.match(r'^(.*?)(?:\s+)?(\d+)$', raw_name)
        if match:
            base_name = match.group(1).strip()
            suffix = match.group(2)
        else:
            base_name = raw_name
            suffix = ''

        letters = ''.join(char for char in base_name.upper() if char.isalpha())[:2]
        if len(letters) < 2:
            letters = ''.join(char for char in base_name.upper() if char.isalnum())[:2] or '??'

        return f'{letters}{suffix}'


class CombatLog(db.Model):
    """Log des actions de combat pour statistiques"""
    id = db.Column(db.Integer, primary_key=True)
    combat_id = db.Column(db.Integer, db.ForeignKey('combat.id'), nullable=False)

    # Acteurs
    actor_id = db.Column(db.Integer, nullable=True)  # Qui fait l'action
    target_id = db.Column(db.Integer, nullable=True)  # Qui subit l'action
    turn_owner_id = db.Column(db.Integer, nullable=True)  # À qui est le tour

    # Action
    action_type = db.Column(db.String(50), nullable=False)  # damage, heal, condition, ac_mod, etc.
    value = db.Column(db.Integer, nullable=True)  # Montant (dégâts, soins, etc.)
    detail = db.Column(db.String(255), nullable=True)  # Détails supplémentaires

    # Contexte temporel
    round_number = db.Column(db.Integer, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    turn_duration = db.Column(db.Float, nullable=True)  # Durée en secondes
