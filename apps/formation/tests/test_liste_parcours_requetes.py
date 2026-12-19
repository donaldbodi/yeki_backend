"""
`GET /api/parcours/` : le nombre de requêtes SQL ne doit pas grandir avec le
nombre de départements et de cours (préchargement). Avant correction, chaque
département et chaque cours imbriqué relançait ses propres requêtes.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.formation.models import Cours, Departement, Lecon, Parcours


def _remplir(parcours, nb_departements):
    for d in range(nb_departements):
        dept = Departement.objects.create(nom=f"Département {d}", parcours=parcours)
        for c in range(2):
            cours = Cours.objects.create(titre=f"Cours {d}-{c}", niveau="Terminale", departement=dept)
            Lecon.objects.create(titre="Leçon", cours=cours, description="")


def _nb_requetes():
    with CaptureQueriesContext(connection) as requetes:
        reponse = APIClient().get("/api/parcours/")
    assert reponse.status_code == 200
    return len(requetes)


@pytest.mark.django_db
def test_requetes_constantes_quel_que_soit_le_volume():
    parcours = Parcours.objects.create(nom="Cursus", type_parcours="cursus")
    _remplir(parcours, 1)
    peu = _nb_requetes()

    _remplir(parcours, 4)
    beaucoup = _nb_requetes()

    # Restent seulement les champs calculés par département (taux moyen…) :
    # au plus quelques requêtes de plus par département ajouté, et non une
    # série par cours et par enseignant.
    assert beaucoup - peu <= 4 * 2, (peu, beaucoup)


@pytest.mark.django_db
def test_reponse_inchangee():
    parcours = Parcours.objects.create(nom="Cursus", type_parcours="cursus")
    _remplir(parcours, 2)

    reponse = APIClient().get("/api/parcours/")

    resultat = reponse.data["results"][0]
    assert resultat["nom"] == "Cursus"
    assert len(resultat["departements"]) == 2
    assert {len(d["cours"]) for d in resultat["departements"]} == {2}
    assert all(d["nb_cours"] == 2 for d in resultat["departements"])
