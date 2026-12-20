"""Tests du pipeline de debrief vocal (STT mocke, Ollama mocke, combats reels en SQLite)."""
import io
import json
import os

import pytest
from flask import Flask
from werkzeug.datastructures import FileStorage

import app.models  # noqa: F401 - enregistre tous les modeles
from app.extensions import db
from app.models.campaign import Campaign
from app.models.character import CharacterTemplate
from app.models.combat import Combat, Combatant, CombatLog
from app.models.episode import Episode, EpisodeVoiceDebrief
from app.models.story_arc import StoryArc
from app.models.user import User
from app.application.use_cases.voice_debrief_service import (
    SttClient,
    SttServiceError,
    VoiceDebriefAccessError,
    VoiceDebriefError,
    VoiceDebriefService,
)

DRAFT = (
    "## Récit\nLe groupe explore la crypte et affronte les goules.\n\n"
    "## Décisions du groupe\n- Ne pas poursuivre les fuyards\n\n"
    "## PNJ rencontrés\n- Abbé Corvin\n\n"
    "## Lieux\n- Monastère de Valbrune\n\n"
    "## Butin et indices\n- Une clé en obsidienne\n\n"
    "## Fils ouverts\n- La porte nord reste verrouillée"
)


@pytest.fixture()
def app_ctx(tmp_path):
    app = Flask(__name__, static_folder=str(tmp_path / 'static'))
    app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/test.db',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        STT_BASE_URL='http://stt.test',
        STT_MODEL_NAME='large-v3-turbo',
        OLLAMA_MODEL='qwen3:8b',
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def seed(app_ctx):
    mj = User(username='mj', email='mj@example.test', role='MJ')
    mj.set_password('x')
    player = User(username='joueur', email='j@example.test', role='Joueur')
    player.set_password('x')
    db.session.add_all([mj, player])
    db.session.flush()
    campaign = Campaign(name="Les Cendres d'Ilarno", mj_id=mj.id)
    db.session.add(campaign)
    db.session.flush()
    arc = StoryArc(campaign_id=campaign.id, name='Acte 1')
    db.session.add(arc)
    db.session.flush()
    episode = Episode(story_arc_id=arc.id, title='La crypte')
    db.session.add(episode)
    db.session.flush()
    tpl = CharacterTemplate(owner_id=mj.id, campaign_id=campaign.id, name='Séverine', character_type='PJ',
                            hp_max=30, hp_current=30, ac_base=14)
    db.session.add(tpl)
    combat = Combat(name='Embuscade de goules', campaign_id=campaign.id, story_arc_id=arc.id,
                    episode_id=episode.id, round=4, is_closed=True)
    db.session.add(combat)
    db.session.flush()
    severine = Combatant(combat_id=combat.id, name='Séverine', type='PJ', hp_max=30, hp_current=12, initiative=15, ac_base=14)
    goule = Combatant(combat_id=combat.id, name='Chef goule', type='Ennemi', hp_max=22, hp_current=0, initiative=10, ac_base=12, is_dead=True)
    db.session.add_all([severine, goule])
    db.session.flush()
    db.session.add_all([
        CombatLog(combat_id=combat.id, actor_id=severine.id, target_id=goule.id, action_type='damage', value=18, round_number=4, detail='critique'),
        CombatLog(combat_id=combat.id, actor_id=goule.id, target_id=severine.id, action_type='damage', value=9, round_number=2),
        CombatLog(combat_id=combat.id, actor_id=severine.id, target_id=goule.id, action_type='damage', value=7, round_number=4),
    ])
    db.session.commit()
    return {'mj': mj, 'player': player, 'campaign': campaign, 'arc': arc, 'episode': episode, 'combat': combat}


def test_build_vocabulary_collects_campaign_names(seed):
    vocab = VoiceDebriefService.build_vocabulary(seed['episode'])
    assert "Les Cendres d'Ilarno" in vocab
    assert 'Séverine' in vocab
    assert 'Chef goule' in vocab
    assert len(vocab) == len(set(vocab))


def test_combat_section_is_deterministic(seed):
    section = VoiceDebriefService.build_combat_section(seed['episode'])
    assert '## Combats de la session' in section
    assert 'Embuscade de goules' in section
    assert 'Rounds : 4' in section
    assert 'Dégâts infligés par les PJ : 25' in section
    assert 'Dégâts subis par les PJ : 9' in section
    assert 'Coups critiques : 1' in section
    assert 'Tombés au combat : Chef goule' in section
    assert 'Coup fatal sur Chef goule : porté par Séverine (7 dégâts, round 4)' in section


def test_combat_section_without_combat(app_ctx, seed):
    ep2 = Episode(story_arc_id=seed['arc'].id, title='Calme plat')
    db.session.add(ep2)
    db.session.commit()
    section = VoiceDebriefService.build_combat_section(ep2)
    assert 'Aucun combat rattaché' in section


def test_normalize_draft_rejects_garbage():
    with pytest.raises(VoiceDebriefError):
        VoiceDebriefService.normalize_draft('trop court')
    with pytest.raises(VoiceDebriefError):
        VoiceDebriefService.normalize_draft('Un long texte sans aucune section attendue, vraiment tres long pour passer le seuil.')
    assert VoiceDebriefService.normalize_draft(DRAFT).startswith('## Récit')


def test_stt_client_requires_configuration(app_ctx, monkeypatch):
    app_ctx.config['STT_BASE_URL'] = ''
    with pytest.raises(SttServiceError):
        SttClient.transcribe('/nonexistent.m4a')


def test_stt_client_parses_response(app_ctx, tmp_path, monkeypatch):
    audio = tmp_path / 'a.m4a'
    audio.write_bytes(b'fake-audio')

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return json.dumps({'texte': 'Bonjour la crypte.', 'langage': 'fr'}).encode()

    captured = {}

    def fake_urlopen(request, timeout=None):
        captured['vocab'] = request.headers.get('X-vocab')
        captured['url'] = request.full_url
        return FakeResponse()

    monkeypatch.setattr('app.application.use_cases.voice_debrief_service.urlopen', fake_urlopen)
    payload = SttClient.transcribe(str(audio), vocabulary='Ilarno, Séverine')
    assert payload['texte'] == 'Bonjour la crypte.'
    assert captured['url'] == 'http://stt.test/transcribe'
    assert 'Ilarno' in captured['vocab']


def test_full_job_pipeline_and_save(app_ctx, seed, monkeypatch, tmp_path):
    # Audio depose via create_debrief
    storage = FileStorage(stream=io.BytesIO(b'fake-audio'), filename='debrief.m4a')
    debrief = VoiceDebriefService.create_debrief(seed['episode'], seed['mj'], storage)
    audio_path = os.path.join(VoiceDebriefService.audio_dir(), debrief.audio_filename)
    assert os.path.exists(audio_path)

    monkeypatch.setattr('app.application.use_cases.voice_debrief_service.NotificationService.create_notification', staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(SttClient, 'transcribe', staticmethod(lambda path, vocabulary='': {'texte': 'Transcription fictive du debrief.'}))
    monkeypatch.setattr(VoiceDebriefService, 'structure_transcript', staticmethod(lambda transcript, vocab, ep: DRAFT))

    VoiceDebriefService._run_job(app_ctx, debrief.id)

    db.session.expire_all()
    refreshed = EpisodeVoiceDebrief.query.get(debrief.id)
    assert refreshed.status == 'done'
    assert refreshed.transcript == 'Transcription fictive du debrief.'
    assert refreshed.draft_summary == DRAFT
    assert 'Embuscade de goules' in refreshed.combat_section
    # Audio supprime apres transcription reussie
    assert refreshed.audio_deleted_at is not None
    assert not os.path.exists(audio_path)

    episode = VoiceDebriefService.save_as_episode_summary(refreshed, seed['mj'], DRAFT + '\n\n' + refreshed.combat_section)
    assert episode.summary_shared.startswith('## Récit')
    assert refreshed.status == 'saved'
    assert refreshed.saved_at is not None


def test_job_failure_keeps_audio(app_ctx, seed, monkeypatch):
    storage = FileStorage(stream=io.BytesIO(b'fake-audio'), filename='debrief.mp3')
    debrief = VoiceDebriefService.create_debrief(seed['episode'], seed['mj'], storage)
    audio_path = os.path.join(VoiceDebriefService.audio_dir(), debrief.audio_filename)

    monkeypatch.setattr('app.application.use_cases.voice_debrief_service.NotificationService.create_notification', staticmethod(lambda *a, **k: None))

    def boom(path, vocabulary=''):
        raise SttServiceError('injoignable')

    monkeypatch.setattr(SttClient, 'transcribe', staticmethod(boom))
    VoiceDebriefService._run_job(app_ctx, debrief.id)

    db.session.expire_all()
    refreshed = EpisodeVoiceDebrief.query.get(debrief.id)
    assert refreshed.status == 'failed'
    assert refreshed.audio_deleted_at is None
    assert os.path.exists(audio_path)


def test_create_debrief_rejects_bad_extension_and_non_mj(app_ctx, seed):
    storage = FileStorage(stream=io.BytesIO(b'x'), filename='notes.txt')
    with pytest.raises(VoiceDebriefError):
        VoiceDebriefService.create_debrief(seed['episode'], seed['mj'], storage)

    storage = FileStorage(stream=io.BytesIO(b'x'), filename='debrief.m4a')
    with pytest.raises(VoiceDebriefAccessError):
        VoiceDebriefService.create_debrief(seed['episode'], seed['player'], storage)


def test_structure_transcript_uses_ollama_chat(app_ctx, seed, monkeypatch):
    captured = {}

    def fake_generate_chat(messages, temperature=None, **kwargs):
        captured['messages'] = messages
        captured['temperature'] = temperature
        return DRAFT

    monkeypatch.setattr(
        'app.application.use_cases.voice_debrief_service.OllamaService.generate_chat',
        staticmethod(fake_generate_chat),
    )
    result = VoiceDebriefService.structure_transcript('Il s est passe des choses.', ['Ilarno'], seed['episode'])
    assert result == DRAFT
    assert captured['temperature'] == 0.2
    assert 'N\'invente rien' in captured['messages'][0]['content'] or 'invente' in captured['messages'][0]['content']
