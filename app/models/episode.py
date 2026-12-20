"""Modeles lies aux episodes d'un arc narratif."""
from datetime import datetime

from app.extensions import db


class Episode(db.Model):
    """Episode d'arc narratif."""

    id = db.Column(db.Integer, primary_key=True)
    story_arc_id = db.Column(db.Integer, db.ForeignKey('story_arc.id'), nullable=False)
    title = db.Column(db.String(120), nullable=False)
    summary_shared = db.Column(db.Text)
    summary_public = db.Column(db.Text)
    summary_generated_at = db.Column(db.DateTime)
    summary_status = db.Column(db.String(32), nullable=False, default='not_generated')
    summary_source_hash = db.Column(db.String(128))
    summary_generation_error = db.Column(db.Text)
    summary_generated_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    summary_model_name = db.Column(db.String(120))
    summary_email_status = db.Column(db.String(32), nullable=False, default='not_sent')
    summary_email_error = db.Column(db.Text)
    summary_last_emailed_at = db.Column(db.DateTime)
    summary_last_emailed_hash = db.Column(db.String(128))
    order_index = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    story_arc = db.relationship('StoryArc', backref=db.backref('episodes', lazy=True, order_by='Episode.order_index'))
    summary_generated_by_user = db.relationship('User', foreign_keys=[summary_generated_by_user_id])


class EpisodeVoiceDebrief(db.Model):
    """Debrief vocal post-session rattache a un episode.

    Pipeline : audio depose -> transcription (faster-whisper) ->
    structuration (Ollama) -> brouillon editable. Le brouillon ne devient
    le resume de l'episode qu'apres validation explicite du MJ
    (saved_at renseigne a ce moment-la). L'audio brut est supprime des
    que la transcription a reussi (audio_deleted_at), seule la
    transcription est conservee.
    """

    id = db.Column(db.Integer, primary_key=True)
    episode_id = db.Column(db.Integer, db.ForeignKey('episode.id'), nullable=False, index=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    audio_filename = db.Column(db.String(255))
    audio_deleted_at = db.Column(db.DateTime)
    # pending -> transcribing -> structuring -> done | failed ; puis saved | discarded
    status = db.Column(db.String(32), nullable=False, default='pending')
    error = db.Column(db.Text)
    transcript = db.Column(db.Text)
    draft_summary = db.Column(db.Text)
    combat_section = db.Column(db.Text)
    stt_model_name = db.Column(db.String(120))
    llm_model_name = db.Column(db.String(120))
    saved_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    episode = db.relationship('Episode', backref=db.backref('voice_debriefs', lazy=True, cascade='all, delete-orphan', order_by='EpisodeVoiceDebrief.created_at.desc()'))
    created_by = db.relationship('User', foreign_keys=[created_by_user_id])


class EpisodeUserNote(db.Model):
    """Notes personnelles par episode et par utilisateur."""

    id = db.Column(db.Integer, primary_key=True)
    episode_id = db.Column(db.Integer, db.ForeignKey('episode.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    notes = db.Column(db.Text)
    private_notes = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    episode = db.relationship('Episode', backref=db.backref('user_notes', lazy=True, cascade='all, delete-orphan'))
    user = db.relationship('User', backref=db.backref('episode_notes', lazy=True, cascade='all, delete-orphan'))

    __table_args__ = (
        db.UniqueConstraint('episode_id', 'user_id', name='uq_episode_note_episode_user'),
    )
