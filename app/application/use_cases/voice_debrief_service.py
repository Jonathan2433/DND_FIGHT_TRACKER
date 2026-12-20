"""Service metier pour le debrief vocal post-session d'un episode.

Pipeline (spec DEBRIEF-VOCAL-SPEC.md) :
  audio depose -> transcription faster-whisper (service STT du Beelink)
  -> structuration Ollama (sections fixes, anti-invention, [incertain])
  -> section combats deterministe depuis le journal de combat
  -> brouillon editable, enregistre comme resume seulement apres
     validation explicite du MJ.

L'audio brut est supprime des que la transcription reussit ; en cas
d'echec il est conserve pour permettre une relance.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
from uuid import uuid4

from flask import current_app

from app.application.use_cases.notification_service import NotificationService
from app.application.use_cases.ollama_service import OllamaService
from app.extensions import db
from app.models.character import CharacterTemplate
from app.models.combat import Combat, CombatLog
from app.models.episode import Episode, EpisodeVoiceDebrief
from app.models.user import User

logger = logging.getLogger(__name__)

GENERIC_DEBRIEF_ERROR = (
    "Le traitement du débrief vocal a échoué. Réessayez plus tard ; "
    "si le problème persiste, prévenez l'administrateur."
)

ALLOWED_AUDIO_EXTENSIONS = {'m4a', 'mp3', 'wav', 'webm', 'ogg', 'oga', 'opus', 'aac', 'mp4'}
ACTIVE_STATUSES = {'pending', 'transcribing', 'structuring'}

STRUCTURE_SYSTEM_PROMPT = (
    "Tu structures le débrief oral d'une session de jeu de rôle dicté par le maître du jeu.\n"
    "Tu transformes la transcription fournie en brouillon de résumé d'épisode, en français,\n"
    "avec exactement ces sections Markdown, dans cet ordre :\n"
    "## Récit\n"
    "## Décisions du groupe\n"
    "## PNJ rencontrés\n"
    "## Lieux\n"
    "## Butin et indices\n"
    "## Fils ouverts\n\n"
    "Règles strictes :\n"
    "- N'invente rien : reprends uniquement les faits présents dans la transcription.\n"
    "- Si une section n'a aucun élément dans la transcription, écris « — » dessous.\n"
    "- Marque [incertain] après tout nom propre dont l'orthographe te semble douteuse.\n"
    "- Garde les noms propres tels qu'ils sont écrits dans la transcription.\n"
    "- Récit : 5 à 10 phrases, à la troisième personne, dans l'ordre des événements.\n"
    "- Les autres sections : listes à puces courtes.\n"
    "- Ne mentionne ni la transcription, ni ces consignes, ni les combats chiffrés "
    "(ils sont ajoutés séparément depuis le journal de jeu)."
)


class VoiceDebriefError(RuntimeError):
    """Erreur de base du debrief vocal."""


class VoiceDebriefAccessError(VoiceDebriefError):
    """Erreur d'autorisation."""


class VoiceDebriefAlreadyRunningError(VoiceDebriefError):
    """Un traitement est deja en cours pour cet episode."""


class SttServiceError(VoiceDebriefError):
    """Erreur d'appel au service de transcription."""


class SttClient:
    """Client HTTP du service de transcription faster-whisper du Beelink."""

    @staticmethod
    def transcribe(audio_path: str, vocabulary: str = '') -> dict[str, Any]:
        base_url = (current_app.config.get('STT_BASE_URL') or '').strip()
        if not base_url:
            raise SttServiceError("STT_BASE_URL n'est pas configuré : service de transcription indisponible.")
        timeout = int(current_app.config.get('STT_TIMEOUT_SECONDS', 900))

        with open(audio_path, 'rb') as fh:
            body = fh.read()

        request = Request(
            base_url.rstrip('/') + '/transcribe',
            data=body,
            method='POST',
            headers={
                'Content-Type': 'application/octet-stream',
                'X-Vocab': quote_plus(vocabulary or ''),
                'X-Filename': os.path.basename(audio_path),
            },
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode('utf-8'))
        except HTTPError as exc:
            raise SttServiceError(f"Erreur HTTP du service de transcription ({exc.code}).") from exc
        except URLError as exc:
            raise SttServiceError("Service de transcription injoignable.") from exc
        except TimeoutError as exc:
            raise SttServiceError("Timeout du service de transcription.") from exc

        text = (payload.get('texte') or '').strip()
        if not text:
            raise SttServiceError("La transcription est vide.")
        return payload


class VoiceDebriefService:
    """Orchestration du debrief vocal d'un episode."""

    # ------------------------------------------------------------------
    # Acces et vocabulaire
    # ------------------------------------------------------------------
    @staticmethod
    def assert_can_manage(user: User, campaign) -> None:
        if user.role == 'Admin':
            return
        if not user.is_mj_of(campaign):
            raise VoiceDebriefAccessError('Seul le MJ de la campagne peut gérer les débriefs vocaux.')

    @staticmethod
    def build_vocabulary(episode: Episode) -> list[str]:
        """Noms propres connus de la campagne (vocabulaire Whisper + Ollama)."""
        campaign = episode.story_arc.campaign
        names: list[str] = []

        def add(value):
            value = (value or '').strip()
            if value and value not in names:
                names.append(value)

        add(campaign.name)
        add(episode.story_arc.name)
        add(episode.title)

        templates = (
            CharacterTemplate.query
            .filter(CharacterTemplate.campaign_id == campaign.id)
            .order_by(CharacterTemplate.name.asc())
            .all()
        )
        for template in templates:
            add(template.name)

        combats = Combat.query.filter_by(episode_id=episode.id).all()
        for combat in combats:
            add(combat.name)
            for combatant in combat.combatants:
                add(combatant.name)

        return names[:80]

    # ------------------------------------------------------------------
    # Section combats deterministe (aucune IA)
    # ------------------------------------------------------------------
    @staticmethod
    def build_combat_section(episode: Episode) -> str:
        combats = (
            Combat.query
            .filter_by(episode_id=episode.id)
            .order_by(Combat.created_at.asc(), Combat.id.asc())
            .all()
        )
        if not combats:
            return "## Combats de la session\n\nAucun combat rattaché à cet épisode."

        blocks = ["## Combats de la session"]
        for idx, combat in enumerate(combats, start=1):
            blocks.append(VoiceDebriefService._render_combat_block(idx, combat))
        return '\n\n'.join(blocks)

    @staticmethod
    def _render_combat_block(idx: int, combat: Combat) -> str:
        logs = (
            CombatLog.query
            .filter_by(combat_id=combat.id)
            .order_by(CombatLog.round_number.asc(), CombatLog.id.asc())
            .all()
        )
        by_id = {c.id: c for c in combat.combatants}
        pjs = [c for c in combat.combatants if (c.type or '').upper() == 'PJ']
        enemies = [c for c in combat.combatants if (c.type or '').upper() != 'PJ']

        rounds = combat.round or 0
        if logs:
            rounds = max(rounds, max(log.round_number or 0 for log in logs))

        lines = [f"### Combat {idx} : {combat.name or 'Sans nom'}"]
        lines.append(f"- Rounds : {rounds}")
        if combat.start_time and combat.end_time:
            seconds = int((combat.end_time - combat.start_time).total_seconds())
            lines.append(f"- Durée : {seconds // 60}:{seconds % 60:02d}")
        if pjs:
            lines.append(f"- Participants PJ : {', '.join(c.name for c in pjs)}")
        if enemies:
            lines.append(f"- Adversaires : {', '.join(c.name for c in enemies)}")

        damage_logs = [log for log in logs if log.action_type == 'damage']
        heal_logs = [log for log in logs if log.action_type == 'heal']
        pj_ids = {c.id for c in pjs}
        damage_by_pj = sum((log.value or 0) for log in damage_logs if log.actor_id in pj_ids)
        damage_taken = sum((log.value or 0) for log in damage_logs if log.target_id in pj_ids)
        heal_total = sum((log.value or 0) for log in heal_logs)
        lines.append(f"- Dégâts infligés par les PJ : {damage_by_pj}")
        lines.append(f"- Dégâts subis par les PJ : {damage_taken}")
        if heal_total:
            lines.append(f"- Soins prodigués : {heal_total}")

        for pj in pjs:
            done = sum((log.value or 0) for log in damage_logs if log.actor_id == pj.id)
            taken = sum((log.value or 0) for log in damage_logs if log.target_id == pj.id)
            if done or taken:
                lines.append(f"  - {pj.name} : {done} dégâts infligés, {taken} subis")

        crit_logs = [log for log in logs if 'crit' in (log.detail or '').lower()]
        if crit_logs:
            lines.append(f"- Coups critiques : {len(crit_logs)}")

        down_names = []
        for log in logs:
            if (log.action_type or '').lower() in {'down', 'ko'}:
                target = by_id.get(log.target_id)
                if target and target.name not in down_names:
                    down_names.append(target.name)
        dead = [c for c in combat.combatants if c.is_dead]
        for c in dead:
            if c.name not in down_names:
                down_names.append(c.name)
        if down_names:
            lines.append(f"- Tombés au combat : {', '.join(down_names)}")

        # Coup fatal : dernier log de degats recu par un combattant mort.
        for c in dead:
            received = [log for log in damage_logs if log.target_id == c.id]
            if received:
                last = received[-1]
                actor = by_id.get(last.actor_id)
                if actor:
                    lines.append(
                        f"- Coup fatal sur {c.name} : porté par {actor.name} "
                        f"({last.value or 0} dégâts, round {last.round_number})"
                    )

        fled = [c.name for c in combat.combatants if c.has_fled]
        if fled:
            lines.append(f"- Fuite : {', '.join(fled)}")

        return '\n'.join(lines)

    # ------------------------------------------------------------------
    # Structuration Ollama
    # ------------------------------------------------------------------
    @staticmethod
    def structure_transcript(transcript: str, vocabulary: list[str], episode: Episode) -> str:
        campaign = episode.story_arc.campaign
        user_prompt = (
            f"Campagne : {campaign.name}\n"
            f"Arc : {episode.story_arc.name}\n"
            f"Épisode : {episode.title}\n"
        )
        if vocabulary:
            user_prompt += (
                "Noms connus de la campagne (orthographe de référence) : "
                + ', '.join(vocabulary) + "\n"
            )
        user_prompt += f"\nTranscription :\n\"\"\"\n{transcript}\n\"\"\""

        raw = OllamaService.generate_chat(
            messages=[
                {'role': 'system', 'content': STRUCTURE_SYSTEM_PROMPT},
                {'role': 'user', 'content': user_prompt},
            ],
            temperature=0.2,
        )
        return VoiceDebriefService.normalize_draft(raw)

    @staticmethod
    def normalize_draft(raw_text: str) -> str:
        content = (raw_text or '').strip()
        if content.startswith('```'):
            content = content.strip('`').strip()
            if content.lower().startswith('markdown'):
                content = content[len('markdown'):].strip()
        if len(content) < 50:
            raise VoiceDebriefError('Le brouillon généré est trop court pour être exploitable.')
        if '## Récit' not in content:
            raise VoiceDebriefError('Le brouillon généré ne respecte pas les sections attendues.')
        return content

    # ------------------------------------------------------------------
    # Depot et traitement asynchrone
    # ------------------------------------------------------------------
    @staticmethod
    def audio_dir() -> str:
        path = os.path.join(current_app.static_folder, 'uploads', 'debriefs')
        os.makedirs(path, exist_ok=True)
        return path

    @staticmethod
    def create_debrief(episode: Episode, user: User, file_storage) -> EpisodeVoiceDebrief:
        VoiceDebriefService.assert_can_manage(user, episode.story_arc.campaign)

        filename = (file_storage.filename or '').strip()
        ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
        if ext not in ALLOWED_AUDIO_EXTENSIONS:
            raise VoiceDebriefError(
                "Format audio non pris en charge (attendu : m4a, mp3, wav, webm, ogg, opus)."
            )

        active = (
            EpisodeVoiceDebrief.query
            .filter(
                EpisodeVoiceDebrief.episode_id == episode.id,
                EpisodeVoiceDebrief.status.in_(ACTIVE_STATUSES),
            )
            .first()
        )
        if active:
            raise VoiceDebriefAlreadyRunningError('Un débrief est déjà en cours de traitement pour cet épisode.')

        debrief = EpisodeVoiceDebrief(
            episode_id=episode.id,
            created_by_user_id=user.id,
            status='pending',
        )
        db.session.add(debrief)
        db.session.flush()

        stored_name = f"episode{episode.id}_debrief{debrief.id}_{uuid4().hex[:8]}.{ext}"
        file_storage.save(os.path.join(VoiceDebriefService.audio_dir(), stored_name))
        debrief.audio_filename = stored_name
        db.session.commit()
        return debrief

    @staticmethod
    def enqueue_processing(debrief_id: int) -> None:
        app = current_app._get_current_object()
        worker = threading.Thread(
            target=VoiceDebriefService._run_job,
            kwargs={'app': app, 'debrief_id': debrief_id},
            daemon=True,
        )
        worker.start()

    @staticmethod
    def _run_job(app, debrief_id: int) -> None:
        with app.app_context():
            debrief = EpisodeVoiceDebrief.query.get(debrief_id)
            if not debrief:
                return
            episode = debrief.episode
            user_id = debrief.created_by_user_id
            try:
                vocabulary = VoiceDebriefService.build_vocabulary(episode)
                audio_path = os.path.join(VoiceDebriefService.audio_dir(), debrief.audio_filename or '')

                debrief.status = 'transcribing'
                db.session.commit()
                payload = SttClient.transcribe(audio_path, vocabulary=', '.join(vocabulary))
                debrief.transcript = (payload.get('texte') or '').strip()
                debrief.stt_model_name = current_app.config.get('STT_MODEL_NAME', 'large-v3-turbo')

                # Audio brut supprime des que la transcription a reussi.
                try:
                    if debrief.audio_filename and os.path.exists(audio_path):
                        os.remove(audio_path)
                    debrief.audio_deleted_at = datetime.utcnow()
                except OSError:
                    logger.warning("Suppression de l'audio du debrief %s impossible", debrief_id)

                debrief.status = 'structuring'
                db.session.commit()

                debrief.draft_summary = VoiceDebriefService.structure_transcript(
                    debrief.transcript, vocabulary, episode
                )
                debrief.combat_section = VoiceDebriefService.build_combat_section(episode)
                debrief.llm_model_name = current_app.config.get('OLLAMA_MODEL')
                debrief.status = 'done'
                debrief.error = None
                db.session.commit()

                NotificationService.create_notification(
                    user_id,
                    "Débrief vocal prêt",
                    f'Le brouillon de débrief de l\'épisode "{episode.title}" est prêt à être relu.',
                    kind=f'episode_debrief:{episode.id}',
                    campaign_id=episode.story_arc.campaign_id,
                )
            except Exception:  # noqa: BLE001 - le job doit toujours terminer proprement
                logger.exception("Echec du traitement du debrief vocal %s", debrief_id)
                db.session.rollback()
                debrief = EpisodeVoiceDebrief.query.get(debrief_id)
                if debrief:
                    debrief.status = 'failed'
                    debrief.error = GENERIC_DEBRIEF_ERROR
                    db.session.commit()
                    NotificationService.create_notification(
                        user_id,
                        "Échec du débrief vocal",
                        f'Le traitement du débrief de l\'épisode "{episode.title}" a échoué. '
                        "L'audio est conservé, vous pouvez relancer le traitement.",
                        kind=f'episode_debrief:{episode.id}',
                        campaign_id=episode.story_arc.campaign_id,
                    )
            finally:
                db.session.remove()

    @staticmethod
    def retry_processing(debrief: EpisodeVoiceDebrief, user: User) -> None:
        VoiceDebriefService.assert_can_manage(user, debrief.episode.story_arc.campaign)
        if debrief.status != 'failed':
            raise VoiceDebriefError('Seul un débrief en échec peut être relancé.')
        if not debrief.audio_filename or debrief.audio_deleted_at:
            raise VoiceDebriefError("L'audio n'est plus disponible pour relancer le traitement.")
        debrief.status = 'pending'
        debrief.error = None
        db.session.commit()

    # ------------------------------------------------------------------
    # Validation du brouillon
    # ------------------------------------------------------------------
    @staticmethod
    def save_as_episode_summary(debrief: EpisodeVoiceDebrief, user: User, final_text: str) -> Episode:
        VoiceDebriefService.assert_can_manage(user, debrief.episode.story_arc.campaign)
        if debrief.status not in {'done', 'saved'}:
            raise VoiceDebriefError("Le brouillon n'est pas encore prêt à être enregistré.")
        final_text = (final_text or '').strip()
        if len(final_text) < 20:
            raise VoiceDebriefError('Le résumé est trop court pour être enregistré.')
        episode = debrief.episode
        episode.summary_shared = final_text
        debrief.draft_summary = final_text
        debrief.status = 'saved'
        debrief.saved_at = datetime.utcnow()
        db.session.commit()
        return episode

    @staticmethod
    def discard(debrief: EpisodeVoiceDebrief, user: User) -> None:
        VoiceDebriefService.assert_can_manage(user, debrief.episode.story_arc.campaign)
        if debrief.audio_filename and not debrief.audio_deleted_at:
            try:
                path = os.path.join(VoiceDebriefService.audio_dir(), debrief.audio_filename)
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                logger.warning("Suppression de l'audio du debrief %s impossible", debrief.id)
        db.session.delete(debrief)
        db.session.commit()
