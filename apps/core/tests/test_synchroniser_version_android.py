"""Publication automatique des versions Android depuis les releases GitHub."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework.test import APIClient

from apps.core.management.commands import synchroniser_version_android as commande
from apps.core.models import AppVersion

pytestmark = pytest.mark.django_db

RELEASE = {
    "tag_name": "v1.0.4",
    "body": "Nouveautés de cette version :\n- Mises à jour réparées.",
    "assets": [
        {"name": "yeki-v1.0.4.apk", "browser_download_url": "https://github.com/x/releases/download/v1.0.4/yeki-v1.0.4.apk"},
        {"name": "version.json", "browser_download_url": "https://github.com/x/releases/download/v1.0.4/version.json"},
    ],
}
META = {"version_name": "v1.0.4", "version_code": 3, "sha256": "ab" * 32, "file_size": 52_000_000}


@pytest.fixture
def github(monkeypatch):
    reponses = {
        commande.URL_DERNIERE_RELEASE: RELEASE,
        RELEASE["assets"][1]["browser_download_url"]: META,
    }
    monkeypatch.setattr(commande, "lire_json", lambda url: reponses[url])


def test_publie_la_nouvelle_version_une_seule_fois(github):
    call_command("synchroniser_version_android")
    call_command("synchroniser_version_android")
    version = AppVersion.objects.get(platform="android")
    assert version.version_code == 3
    assert version.version_name == "v1.0.4"
    assert version.download_url.endswith("yeki-v1.0.4.apk")
    assert version.checksum_sha256 == "ab" * 32
    assert version.file_size == 52_000_000
    assert "Mises à jour réparées" in version.changelog


def test_release_incomplete_refusee(monkeypatch):
    monkeypatch.setattr(commande, "lire_json", lambda url: {"tag_name": "v9", "assets": []})
    with pytest.raises(CommandError):
        call_command("synchroniser_version_android")
    assert not AppVersion.objects.exists()


def test_application_installee_voit_la_mise_a_jour(github):
    call_command("synchroniser_version_android")
    client = APIClient()
    ancienne = client.get("/api/latest-version/", {"platform": "android", "current_version": 2}).data
    assert ancienne["is_update_available"] is True
    assert ancienne["download_url"].endswith(".apk")
    a_jour = client.get("/api/latest-version/", {"platform": "android", "current_version": 3}).data
    assert a_jour["is_update_available"] is False
    obligatoire = client.get("/api/app/version/", {"plateforme": "android", "build": 2}).data
    assert obligatoire["mise_a_jour_disponible"] is True
    assert obligatoire["obligatoire"] is False


def test_site_propose_la_version_publiee(github, client):
    call_command("synchroniser_version_android")
    html = client.get("/", HTTP_HOST="yekigroupe.com").content.decode()
    # Le bouton passe par le lien compté, qui mène à l'APK publié.
    assert 'href="/telecharger/android/"' in html
    redirection = client.get("/telecharger/android/", HTTP_HOST="yekigroupe.com")
    assert redirection["Location"] == "https://github.com/x/releases/download/v1.0.4/yeki-v1.0.4.apk"
    assert "Version v1.0.4" in html
