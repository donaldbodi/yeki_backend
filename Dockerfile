# Image de production : sert HTTP + WebSocket dans le même process via
# Daphne (serveur ASGI officiel de Channels), derrière Caddy (voir
# docker-compose.prod.yml).
FROM python:3.13-slim

# Pas de .pyc/.pyo persistés dans l'image (inutiles, alourdissent) ; sortie
# non bufferisée pour que les logs apparaissent immédiatement dans `docker compose logs`.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

WORKDIR /app

# psycopg2-binary et Pillow embarquent déjà leurs dépendances C (libpq,
# libjpeg/zlib) sous forme de wheels manylinux — aucun paquet système
# supplémentaire nécessaire pour l'instant. À revoir si un futur ajout à
# requirements.txt en réclame un (ex. WeasyPrint pour des PDF générés).
# Polices DejaVu : texte des certificats de fin de formation
# (apps/formation/certificats.py).
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN chmod +x entrypoint.sh

# `migrate`/`collectstatic` tournent à chaque démarrage de conteneur (pas au
# build) — nécessitent les variables d'environnement réelles (SECRET_KEY,
# DATABASE_URL...), qui n'existent qu'à l'exécution, pas au build de l'image.
ENTRYPOINT ["./entrypoint.sh"]
