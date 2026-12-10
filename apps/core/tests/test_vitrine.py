"""Site vitrine (yekigroupe.com) : page d'accueil, robots.txt et sitemap."""

import pytest

from apps.core.models import AppVersion

pytestmark = pytest.mark.django_db


def test_accueil_domaine_principal_pointe_vers_app_yekigroupe(client):
    reponse = client.get("/", HTTP_HOST="yekigroupe.com")
    html = reponse.content.decode()
    assert reponse.status_code == 200
    assert '<link rel="canonical" href="https://yekigroupe.com/">' in html
    assert 'href="https://app.yekigroupe.com"' in html
    assert "réseau social éducatif" in html
    assert '"@type": "Organization"' in html
    # Sans version publiée, le lien vise l'APK servi par le site lui-même.
    assert "app/yeki-v.1.0.3" in html


def test_accueil_hors_domaine_garde_yeki_web_firebase(client):
    html = client.get("/", HTTP_HOST="158-69-178-164.sslip.io").content.decode()
    assert 'href="https://yeki-84b1a.web.app"' in html
    assert "app.yekigroupe.com\"" not in html


def test_accueil_utilise_la_version_android_publiee(client):
    AppVersion.objects.create(
        platform="android", canal="stable", version_code=7, version_name="v1.2.0",
        download_url="https://cdn.exemple.test/yeki.apk", min_version_code=1, is_active=True,
    )
    html = client.get("/", HTTP_HOST="yekigroupe.com").content.decode()
    assert 'href="https://cdn.exemple.test/yeki.apk"' in html
    assert '"downloadUrl": "https://cdn.exemple.test/yeki.apk"' in html
    assert "Version v1.2.0" in html


def test_robots_indexable_seulement_sur_le_domaine_principal(client):
    principal = client.get("/robots.txt", HTTP_HOST="yekigroupe.com").content.decode()
    assert "Allow: /" in principal
    assert "Sitemap: https://yekigroupe.com/sitemap.xml" in principal
    technique = client.get("/robots.txt", HTTP_HOST="api.yekigroupe.com").content.decode()
    assert "Disallow: /" in technique and "Sitemap" not in technique


def test_sitemap(client):
    reponse = client.get("/sitemap.xml", HTTP_HOST="yekigroupe.com")
    assert reponse.status_code == 200
    assert reponse["Content-Type"].startswith("application/xml")
    assert "<loc>https://yekigroupe.com/</loc>" in reponse.content.decode()


def test_balise_google_site_verification(client, settings):
    settings.GOOGLE_SITE_VERIFICATION = "jeton-test"
    html = client.get("/", HTTP_HOST="yekigroupe.com").content.decode()
    assert '<meta name="google-site-verification" content="jeton-test">' in html
