# Déploiement ExalQuest — Beelink (depuis juillet 2026)

## Contexte

ExalQuest a été migré du VPS Hostinger vers le Beelink en juillet 2026
(dossier de migration : `/srv/migrations/incoming/migration-exalquest-prod-20260709-215000`).

En production sur le Beelink :

- dossier de l'app : `/srv/docker/apps/exalquest` (copie de fichiers, **pas** un checkout git) ;
- conteneurs : `fight_tracker_web` (image `exalquest-web`, `127.0.0.1:5000`) et `exalquest_db` (postgres:16) ;
- `docker-compose.yml` **spécifique au Beelink** (réseau externe `caddy_net`, noms de conteneurs) :
  ne jamais l'écraser avec celui du dépôt sans comparer ;
- Caddy (conteneur) termine HTTPS et renvoie vers `127.0.0.1:5000`.

Les anciens workflows GitHub (`deploy.yml`, `deploy-preprod.yml`) visaient toujours
Hostinger (`ssh … /opt/exalquest/deploy.sh`) : chaque push sur `master`/`preprod`
produisait un run en échec (exit 255). Depuis le 2026-12-20, ils sont en
déclenchement manuel uniquement et ne font qu'afficher un rappel. Le déploiement
est manuel, depuis le Beelink.

## Déployer une version (procédure actuelle)

1. Sauvegarder le dossier actuel :
   ```bash
   cp -a /srv/docker/apps/exalquest /srv/docker/apps/exalquest.bak-AAAA-MM-JJ
   ```
2. Mettre à jour les fichiers de code dans `/srv/docker/apps/exalquest`
   (archive des fichiers modifiés, ou conversion en checkout git — voir plus bas).
   Ne pas toucher : `.env`, `instance/`, `static/uploads/`, `docker-compose.yml` (version Beelink).
3. Rebuild et migrations :
   ```bash
   cd /srv/docker/apps/exalquest
   ./deploy.sh        # rebuild + flask db upgrade ; sans .git, il prévient qu'aucun code n'a été tiré
   ```
4. Vérifier le site (page d'accueil, une page combat, la bibliothèque de sorts).

Retour arrière : restaurer le dossier `.bak-*` à la place, puis
`docker compose up -d --build`.

## Durable : convertir le dossier en checkout git (à faire une fois)

```bash
cd /srv/docker/apps
mv exalquest exalquest-copie-pre-git
git clone https://github.com/Jonathan2433/DND_FIGHT_TRACKER.git exalquest
# Reprendre les éléments propres au serveur depuis la copie :
cp exalquest-copie-pre-git/.env exalquest/.env
cp exalquest-copie-pre-git/docker-compose.yml exalquest/docker-compose.yml   # version Beelink
cp -a exalquest-copie-pre-git/instance/. exalquest/instance/ 2>/dev/null || true
cp -a exalquest-copie-pre-git/static/uploads/. exalquest/static/uploads/
cd exalquest && docker compose up -d --build
```

Après conversion, `./deploy.sh` fait le cycle complet : `git pull origin master`,
rebuild, migrations. L'ancienne copie `exalquest-copie-pre-git` peut être supprimée
une fois le site vérifié.

## Piste ultérieure

Un runner GitHub **self-hosted** sur le Beelink (comme pour Ticket Master)
permettrait de redéclencher un déploiement automatique sur push `master`,
sans exposer de SSH public. Non mis en place pour l'instant.
