# Service de transcription (débrief vocal)

Service HTTP faster-whisper utilisé par la fonctionnalité « Débrief vocal »
des épisodes ExalQuest. Voir `docs/DEPLOIEMENT-BEELINK.md` pour la mise
en production sur le Beelink.

## API

- `GET /health` → `{"status": "ok", "model": "large-v3-turbo"}`
- `POST /transcribe` — corps : audio brut (m4a/mp3/wav/webm/ogg/opus,
  64 Mo max) ; en-têtes : `X-Vocab` (vocabulaire de campagne, URL-encodé,
  transmis comme prompt initial Whisper), `X-Filename` (pour l'extension).
  Réponse : `{"texte", "langage", "duree_audio_s", "transcription_s", "model"}`.

Le modèle (large-v3-turbo int8) est chargé une fois au démarrage et reste
en mémoire (~1,6 Go de cache HuggingFace à monter en volume).

## Lancement (Beelink, compte bulle)

```bash
docker build -t exalquest-stt stt-service/
docker run -d --name exalquest-stt --restart unless-stopped \
  -p 100.89.236.1:8899:8899 \
  -v /home/bulle/stt/cache:/root/.cache/huggingface \
  exalquest-stt
```

Publication uniquement sur l'IP Tailscale du Beelink : le service n'est
joignable que depuis le tailnet (dont le conteneur web ExalQuest, via
`STT_BASE_URL=http://100.89.236.1:8899` dans le `.env` de l'app).
