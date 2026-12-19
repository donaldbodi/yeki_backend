"""
Progression d'une leçon : monotone. Le client envoie 10 % à chaque
ouverture de leçon ; cela ne doit jamais faire redescendre une progression
ni « dé-terminer » une leçon terminée (bug « l'évolution de l'apprenant est
perdue »).
"""

import pytest

from apps.formation.models import Lecon, ProgressionLecon

URL = "/api/apprenant/marquer-lecon/"


@pytest.fixture
def lecon(db, cours):
    return Lecon.objects.create(titre="Leçon 1", cours=cours, description="")


@pytest.mark.django_db
def test_rouvrir_une_lecon_terminee_ne_perd_pas_la_progression(client_apprenant, user_apprenant, lecon):
    assert client_apprenant.post(URL, {"lecon_id": lecon.id, "pourcentage": 100}, format="json").status_code == 200
    rep = client_apprenant.post(URL, {"lecon_id": lecon.id, "pourcentage": 10}, format="json")
    assert rep.status_code == 200
    assert rep.data["pourcentage"] == 100
    assert rep.data["terminee"] is True
    prog = ProgressionLecon.objects.get(apprenant=user_apprenant, lecon=lecon)
    assert prog.pourcentage == 100 and prog.terminee


@pytest.mark.django_db
def test_la_progression_augmente(client_apprenant, lecon):
    client_apprenant.post(URL, {"lecon_id": lecon.id, "pourcentage": 10}, format="json")
    rep = client_apprenant.post(URL, {"lecon_id": lecon.id, "pourcentage": 60}, format="json")
    assert rep.data["pourcentage"] == 60
    assert rep.data["terminee"] is False
    rep = client_apprenant.post(URL, {"lecon_id": lecon.id, "pourcentage": 30}, format="json")
    assert rep.data["pourcentage"] == 60
