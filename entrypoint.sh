#!/bin/sh
# Point d'entrée du conteneur backend (voir docs/DEPLOIEMENT_OVH.md).
# `set -e` : tout échec (migration ratée, collectstatic cassé) arrête le
# démarrage plutôt que de laisser Daphne servir une app à moitié en état —
# mieux vaut un conteneur qui ne démarre pas qu'un serveur qui répond avec un
# schéma de base de données périmé.
set -e

# Commande explicite (ex. `docker compose run --rm web python manage.py ...`) :
# on l'exécute telle quelle, sans démarrer Daphne.
if [ "$#" -gt 0 ]; then
    exec "$@"
fi

# Conteneur WebSocket (service `ws`) : Daphne seul, sans migrations ni
# collectstatic, déjà faits par le conteneur `web`.
if [ "${SERVEUR:-http}" = "ws" ]; then
    echo "→ Démarrage Daphne (WebSocket du forum)..."
    exec daphne -b 0.0.0.0 -p 8000 config.asgi:application
fi

echo "→ Migrations..."
python manage.py migrate --noinput

echo "→ Fichiers statiques..."
python manage.py collectstatic --noinput

# HTTP par Gunicorn : plusieurs processus et threads traitent les requêtes en
# parallèle. Sous Daphne, toutes les vues Django synchrones (toute l'API)
# passaient par un seul thread : les requêtes de tous les utilisateurs
# s'attendaient les unes les autres.
echo "→ Démarrage Gunicorn (HTTP)..."
exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-3}" \
    --worker-class gthread \
    --threads "${GUNICORN_THREADS:-4}" \
    --timeout 120 \
    --graceful-timeout 30 \
    --keep-alive 5 \
    --access-logfile - \
    --access-logformat '%(h)s "%(r)s" %(s)s %(b)s %(M)sms'
