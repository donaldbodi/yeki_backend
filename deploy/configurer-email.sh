#!/bin/sh
# Branche la boîte email pro OVH sur Yéki. À lancer depuis le dossier du backend :
#   sh deploy/configurer-email.sh ubuntu@IP_DU_VPS
# Demande l'adresse et le mot de passe (saisie masquée), les écrit dans
# /opt/yeki/.env (copie de sauvegarde : .env.avant-email), redémarre l'API
# puis envoie un email de test à cette même adresse.
set -eu
CIBLE="${1:?Usage : sh deploy/configurer-email.sh utilisateur@hote}"

printf "Adresse email OVH (ex. noreply@yekigroupe.com) : "
read -r ADRESSE
printf "Mot de passe de cette boîte (saisie masquée) : "
stty -echo 2>/dev/null || true
read -r MDP
stty echo 2>/dev/null || true
echo

case "$MDP" in
  *"'"*) echo "Le mot de passe ne doit pas contenir d'apostrophe ('). Changez-le dans l'espace client OVH."; exit 1 ;;
esac

# Les valeurs voyagent en base64 dans le script envoyé sur l'entrée standard
# de ssh : elles n'apparaissent ni dans une ligne de commande ni dans un historique.
A64=$(printf %s "$ADRESSE" | base64 | tr -d '\n')
M64=$(printf %s "$MDP" | base64 | tr -d '\n')

ssh "$CIBLE" sh -s <<SCRIPT
set -eu
cd /opt/yeki
A=\$(echo '$A64' | base64 -d)
M=\$(echo '$M64' | base64 -d)
cp .env .env.avant-email
grep -v -e '^EMAIL_HOST_USER=' -e '^EMAIL_HOST_PASSWORD=' -e '^DEFAULT_FROM_EMAIL=' .env > .env.tmp || true
{
  printf "EMAIL_HOST_USER='%s'\n" "\$A"
  printf "EMAIL_HOST_PASSWORD='%s'\n" "\$M"
  printf "DEFAULT_FROM_EMAIL='Yéki <%s>'\n" "\$A"
} >> .env.tmp
mv .env.tmp .env
chmod 600 .env
docker compose -f docker-compose.prod.yml up -d web >/dev/null 2>&1
echo "API redémarrée, envoi d'un email de test…"
sleep 20
docker exec yeki-web-1 python -c '
import django
django.setup()
from django.conf import settings
from django.core.mail import send_mail
send_mail("Yéki : email pro opérationnel", "Les emails automatiques de Yéki partent bien.", None, [settings.EMAIL_HOST_USER])
print("OK : email de test envoyé à", settings.EMAIL_HOST_USER)
'
SCRIPT
