"""
Publie automatiquement la dernière version Android de Yéki.

La CI du dépôt de l'application crée une « release » GitHub pour chaque
nouveau numéro de version : l'APK signé et un `version.json`
(`version_name`, `version_code`, `sha256`, `file_size`). Cette commande lit
la dernière release publique et, si son `version_code` n'est pas encore
connu, crée la ligne `AppVersion` correspondante. Dès lors :

- le bouton « Télécharger » du site (yekigroupe.com) pointe vers ce fichier ;
- `/api/latest-version/` et `/api/app/version/` le proposent aux
  applications installées, qui se mettent à jour elles-mêmes.

Idempotente : lancée toutes les 10 minutes par cron (deploy/taches.cron).
Usage : `python manage.py synchroniser_version_android`.
"""

import json
import urllib.request

from django.core.management.base import BaseCommand, CommandError

from apps.core.models import AppVersion

DEPOT = "donaldbodi/yeki_app"
URL_DERNIERE_RELEASE = f"https://api.github.com/repos/{DEPOT}/releases/latest"


def lire_json(url: str):
    requete = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "yeki-serveur"},
    )
    with urllib.request.urlopen(requete, timeout=30) as reponse:
        return json.load(reponse)


class Command(BaseCommand):
    help = "Enregistre la dernière version Android publiée sur GitHub (APK + version.json)."

    def handle(self, *args, **options):
        try:
            release = lire_json(URL_DERNIERE_RELEASE)
        except Exception as erreur:  # réseau, 404 tant qu'aucune release n'existe…
            raise CommandError(f"Release GitHub illisible : {erreur}") from erreur

        fichiers = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
        url_apk = next((url for nom, url in fichiers.items() if nom.endswith(".apk")), None)
        if not url_apk or "version.json" not in fichiers:
            raise CommandError(f"Release {release.get('tag_name')} incomplète (APK ou version.json absent).")

        meta = lire_json(fichiers["version.json"])
        version_code = int(meta["version_code"])
        if AppVersion.objects.filter(platform="android", canal="stable", version_code=version_code).exists():
            self.stdout.write(f"Version {meta['version_name']} ({version_code}) déjà publiée.")
            return

        AppVersion.objects.create(
            platform="android",
            canal="stable",
            version_code=version_code,
            version_name=meta["version_name"],
            download_url=url_apk,
            checksum_sha256=meta.get("sha256", ""),
            file_size=int(meta.get("file_size", 0)),
            changelog=(release.get("body") or "").strip(),
            min_version_code=1,
            force_update=False,
            is_active=True,
        )
        self.stdout.write(self.style.SUCCESS(f"Version {meta['version_name']} ({version_code}) publiée."))
