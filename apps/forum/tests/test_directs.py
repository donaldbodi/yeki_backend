"""Directs vidéo du forum : programmation, accès, tour de parole, fin, webhook."""

import base64
import hashlib
import json
import time
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Profile
from apps.forum import livekit
from apps.forum.models import SeanceDirect
from apps.paiement.models import AbonnementPremium


@pytest.fixture(autouse=True)
def _livekit(settings):
    settings.LIVEKIT_API_KEY = "cle-test"
    settings.LIVEKIT_API_SECRET = "secret-de-test-assez-long"
    settings.LIVEKIT_ENREGISTREMENT = True
    appels = []
    with patch("apps.forum.livekit._appeler", side_effect=lambda *a, **k: appels.append((a, k)) or {"egress_id": "EG1"}):
        yield appels


@pytest.fixture
def cours_anime(cours, user_enseignant_principal):
    cours.enseignant_principal = user_enseignant_principal.profile
    cours.save(update_fields=["enseignant_principal"])
    return cours


def _eleve_abonne(nom, departement):
    u = User.objects.create_user(username=nom, password="x")
    Profile.objects.create(user=u, user_type="apprenant", departement=departement, is_active=True)
    AbonnementPremium.objects.create(
        utilisateur=u, departement=departement, type_abonnement="annuel", fin=timezone.now() + timedelta(days=300)
    )
    return u


@pytest.mark.django_db
def test_seul_l_enseignant_principal_lance_un_direct(client_enseignant_principal, client_apprenant_premium, cours_anime):
    url = reverse("forum-directs")
    r = client_apprenant_premium.post(url, {"cours_id": cours_anime.id, "titre": "Révision"}, format="json")
    assert r.status_code == 403
    r = client_enseignant_principal.post(url, {"cours_id": cours_anime.id, "titre": "Révision"}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["statut"] == "en_cours"


@pytest.mark.django_db
def test_direct_programme_ferme_aux_eleves_avant_l_heure(client_enseignant_principal, client_apprenant_premium, cours_anime):
    demain = (timezone.now() + timedelta(days=1)).isoformat()
    r = client_enseignant_principal.post(
        reverse("forum-directs"), {"cours_id": cours_anime.id, "titre": "Bac blanc", "debut_prevu": demain}, format="json"
    )
    assert r.data["statut"] == "programme"
    seance_id = r.data["id"]
    r = client_apprenant_premium.post(reverse("forum-direct-rejoindre", args=[seance_id]))
    assert r.status_code == 409

    # À l'heure prévue, la commande ouvre la séance.
    SeanceDirect.objects.filter(pk=seance_id).update(debut_prevu=timezone.now() - timedelta(minutes=1))
    call_command("ouvrir_directs")
    seance = SeanceDirect.objects.get(pk=seance_id)
    assert seance.statut == "en_cours" and seance.notifie
    r = client_apprenant_premium.post(reverse("forum-direct-rejoindre", args=[seance_id]))
    assert r.status_code == 200, r.data
    assert r.data["jeton"].count(".") == 2 and r.data["url"]


@pytest.mark.django_db
def test_jeton_eleve_sans_micro_jeton_enseignant_animateur(client_enseignant_principal, client_apprenant_premium, cours_anime):
    seance_id = client_enseignant_principal.post(
        reverse("forum-directs"), {"cours_id": cours_anime.id, "titre": "Cours"}, format="json"
    ).data["id"]

    def droits(jeton):
        charge = jeton.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(charge + "=" * (-len(charge) % 4)))["video"]

    eleve = droits(client_apprenant_premium.post(reverse("forum-direct-rejoindre", args=[seance_id])).data["jeton"])
    assert eleve["canPublishSources"] == ["camera"] and "roomAdmin" not in eleve
    prof = droits(client_enseignant_principal.post(reverse("forum-direct-rejoindre", args=[seance_id])).data["jeton"])
    assert prof["roomAdmin"] is True and "canPublishSources" not in prof
    assert SeanceDirect.objects.get(pk=seance_id).egress_id == "EG1"  # enregistrement lancé


@pytest.mark.django_db
def test_une_seule_intervention_a_la_fois(client_enseignant_principal, client_apprenant_premium, cours_anime, departement):
    seance_id = client_enseignant_principal.post(
        reverse("forum-directs"), {"cours_id": cours_anime.id, "titre": "Cours"}, format="json"
    ).data["id"]
    autre = _eleve_abonne("autre_eleve", departement)
    from rest_framework.authtoken.models import Token
    from rest_framework.test import APIClient

    client_autre = APIClient()
    client_autre.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=autre).key}")

    assert client_apprenant_premium.post(reverse("forum-direct-intervenir", args=[seance_id])).status_code == 200
    r = client_autre.post(reverse("forum-direct-intervenir", args=[seance_id]))
    assert r.status_code == 409 and "a déjà la parole" in r.data["detail"]
    assert client_apprenant_premium.post(reverse("forum-direct-liberer", args=[seance_id])).status_code == 200
    assert client_autre.post(reverse("forum-direct-intervenir", args=[seance_id])).status_code == 200
    # L'enseignant peut reprendre la parole.
    assert client_enseignant_principal.post(reverse("forum-direct-liberer", args=[seance_id])).status_code == 200
    assert SeanceDirect.objects.get(pk=seance_id).intervenant is None


@pytest.mark.django_db
def test_seul_l_animateur_termine(client_enseignant_principal, client_apprenant_premium, cours_anime):
    seance_id = client_enseignant_principal.post(
        reverse("forum-directs"), {"cours_id": cours_anime.id, "titre": "Cours"}, format="json"
    ).data["id"]
    assert client_apprenant_premium.post(reverse("forum-direct-terminer", args=[seance_id])).status_code == 403
    r = client_enseignant_principal.post(reverse("forum-direct-terminer", args=[seance_id]))
    assert r.status_code == 200 and r.data["statut"] == "termine"


@pytest.mark.django_db
def test_webhook_signe_seulement(client):
    corps = json.dumps({"event": "room_started"}).encode()
    assert client.post(reverse("forum-directs-webhook"), corps, content_type="application/webhook+json").status_code == 401
    charge = {
        "iss": "cle-test",
        "exp": int(time.time()) + 60,
        "sha256": base64.b64encode(hashlib.sha256(corps).digest()).decode(),
    }
    jeton = livekit._signer(charge)
    r = client.post(
        reverse("forum-directs-webhook"), corps, content_type="application/webhook+json", HTTP_AUTHORIZATION=jeton
    )
    assert r.status_code == 200
