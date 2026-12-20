#!/usr/bin/env python3
"""Service HTTP de transcription pour le debrief vocal ExalQuest.

faster-whisper (large-v3-turbo, int8, CPU) expose en HTTP sur le Beelink :
  GET  /health     -> {"status": "ok", "model": "large-v3-turbo"}
  POST /transcribe -> corps = audio brut (m4a/mp3/wav/webm/ogg/opus),
                      en-tete X-Vocab = vocabulaire (URL-encode, transmis
                      comme prompt initial Whisper), X-Filename optionnel.
                      Reponse JSON : {"texte": ..., "langage": ...,
                      "duree_audio_s": ..., "transcription_s": ...}

Le modele est charge une seule fois au demarrage et reste en memoire.
Aucune dependance web : bibliotheque standard uniquement.
"""
import json
import os
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote_plus

from faster_whisper import WhisperModel

MODEL_NAME = os.environ.get('STT_MODEL', 'large-v3-turbo')
PORT = int(os.environ.get('STT_PORT', '8899'))
CPU_THREADS = int(os.environ.get('STT_CPU_THREADS', '12'))

print(f"Chargement du modele {MODEL_NAME}...", flush=True)
_t0 = time.time()
MODEL = WhisperModel(MODEL_NAME, device='cpu', compute_type='int8', cpu_threads=CPU_THREADS)
print(f"Modele charge en {time.time() - _t0:.1f} s", flush=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # journalise sur stderr comme d'habitude
        super().log_message(fmt, *args)

    def _json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/health':
            self._json(200, {'status': 'ok', 'model': MODEL_NAME})
        else:
            self._json(404, {'error': 'not_found'})

    def do_POST(self):
        if self.path != '/transcribe':
            self._json(404, {'error': 'not_found'})
            return
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0:
            self._json(400, {'error': 'empty_body'})
            return
        if length > 64 * 1024 * 1024:
            self._json(413, {'error': 'too_large'})
            return
        data = self.rfile.read(length)
        vocab = unquote_plus(self.headers.get('X-Vocab') or '')
        filename = self.headers.get('X-Filename') or 'audio.webm'
        suffix = os.path.splitext(filename)[1] or '.webm'

        tmp = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as fh:
                fh.write(data)
                tmp = fh.name
            t0 = time.time()
            segments, info = MODEL.transcribe(
                tmp,
                language='fr',
                beam_size=5,
                vad_filter=True,
                initial_prompt=vocab or None,
            )
            text = ' '.join(s.text.strip() for s in segments).strip()
            self._json(200, {
                'texte': text,
                'langage': info.language,
                'duree_audio_s': round(info.duration, 1),
                'transcription_s': round(time.time() - t0, 1),
                'model': MODEL_NAME,
            })
        except Exception as exc:  # noqa: BLE001 - renvoyer une erreur JSON propre
            self._json(500, {'error': f'transcription_failed: {exc}'})
        finally:
            if tmp and os.path.exists(tmp):
                os.remove(tmp)


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
