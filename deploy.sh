#!/bin/bash
# Déploiement ExalQuest sur le Beelink — à lancer depuis le dossier de l'app :
#   cd /srv/docker/apps/exalquest && ./deploy.sh
# Voir docs/DEPLOIEMENT-BEELINK.md pour le contexte et le retour arrière.
set -e

cd "$(dirname "$0")"

echo "==> Starting ExalQuest deployment ($(pwd))"

if [ -d .git ]; then
  echo "==> Pull latest code"
  git pull origin master
else
  echo "==> ATTENTION : ce dossier n'est pas un checkout git, aucun code n'a été mis à jour."
  echo "    Synchronise d'abord les fichiers (voir docs/DEPLOIEMENT-BEELINK.md), puis relance."
fi

echo "==> Rebuild and restart containers"
docker compose up -d --build

echo "==> Apply database migrations"
docker compose exec -T web flask db upgrade

echo "==> Deployment finished successfully"
