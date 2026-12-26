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
    assert 'href="/telecharger/android/"' in html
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


def test_accueil_en_anglais_et_cookie_de_langue(client):
    reponse = client.get("/?lang=en", HTTP_HOST="yekigroupe.com")
    html = reponse.content.decode()
    assert '<html lang="en">' in html
    assert "educational social network" in html
    assert reponse.cookies["yeki_lang"].value == "en"
    # Le cookie est ensuite respecté sans paramètre.
    client.cookies["yeki_lang"] = "en"
    assert '<html lang="en">' in client.get("/", HTTP_HOST="yekigroupe.com").content.decode()


def test_langue_du_navigateur(client):
    html = client.get("/", HTTP_HOST="yekigroupe.com", HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9").content.decode()
    assert '<html lang="en">' in html


def test_versions_absentes_annoncees_bientot_disponibles(client):
    html = client.get("/", HTTP_HOST="yekigroupe.com").content.decode()
    for code in ("android", "ios", "desktop", "web"):
        assert f'data-plateforme="{code}"' in html
    # iOS et ordinateur pas encore publiés : bouton « Bientôt disponible ».
    assert html.count("data-bientot") == 2
    AppVersion.objects.create(
        platform="ios", canal="stable", version_code=1, version_name="v1.0.0",
        download_url="https://cdn.exemple.test/yeki.ipa", min_version_code=1, is_active=True,
    )
    html = client.get("/", HTTP_HOST="yekigroupe.com").content.decode()
    assert html.count("data-bientot") == 1
    assert 'href="https://cdn.exemple.test/yeki.ipa"' in html


def test_aucune_mention_de_pays_ou_de_langue_reservee(client):
    for lang in ("fr", "en"):
        html = client.get(f"/?lang={lang}", HTTP_HOST="yekigroupe.com").content.decode().lower()
        for mot in ("cameroun", "cameroon", "francophone"):
            assert mot not in html


def test_telechargement_android_compte_et_redirige(client):
    from apps.core.frequentation import resume
    from apps.core.models import Frequentation

    AppVersion.objects.create(
        platform="android", canal="stable", version_code=7, version_name="v1.2.0",
        download_url="https://cdn.exemple.test/yeki.apk", min_version_code=1, is_active=True,
    )
    navigateur = "Mozilla/5.0 (Linux; Android 13) Chrome/120 Mobile"
    for _ in range(2):
        reponse = client.get("/telecharger/android/", HTTP_HOST="yekigroupe.com", HTTP_USER_AGENT=navigateur)
        assert reponse.status_code == 302 and reponse["Location"] == "https://cdn.exemple.test/yeki.apk"
    # Un robot n'est pas compté.
    client.get("/telecharger/android/", HTTP_HOST="yekigroupe.com", HTTP_USER_AGENT="Googlebot/2.1")
    ligne = Frequentation.objects.get(source="android")
    assert ligne.nombre == 2
    assert resume()["android"]["total"] == {"visiteurs": 1, "total": 2}


def test_visite_du_site_et_de_yeki_web_comptees(client):
    from apps.core.frequentation import resume

    navigateur = "Mozilla/5.0 (Windows NT 10.0) Firefox/130"
    client.get("/", HTTP_HOST="yekigroupe.com", HTTP_USER_AGENT=navigateur)
    assert client.post("/api/frequentation/web/", HTTP_USER_AGENT=navigateur).status_code == 204
    chiffres = resume()
    assert chiffres["site"]["aujourdhui"]["visiteurs"] == 1
    assert chiffres["web"]["trente_jours"]["visiteurs"] == 1
