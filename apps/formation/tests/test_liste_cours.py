"""
P9.6 : `GET /cours/` (`liste_cours`) était écrite et documentée mais jamais
câblée dans les urls — l'onglet « Tous les cours » de l'administration
générale (frontend) était donc systématiquement vide. Vérifie que la route
répond désormais, et que le filtrage par rôle déjà écrit dans la vue est
respecté (admin voit tout, cadre seulement son département).
"""

import pytest
from django.urls import reverse
from rest_framework import status

from apps.formation.models import Cours


@pytest.mark.django_db
def test_admin_voit_tous_les_cours(client_admin, cours, departement):
    autre_departement = departement.parcours.departements.create(nom="Autre département")
    Cours.objects.create(titre="Autre cours", niveau="Terminale", departement=autre_departement)

    response = client_admin.get(reverse("liste-cours"))

    assert response.status_code == status.HTTP_200_OK
    titres = {c["titre"] for c in response.data["results"]}
    assert titres == {cours.titre, "Autre cours"}


@pytest.mark.django_db
def test_cadre_ne_voit_que_les_cours_de_son_departement(
    client_enseignant_cadre, user_enseignant_cadre, cours, departement
):
    departement.cadre = user_enseignant_cadre.profile
    departement.save(update_fields=["cadre"])
    autre_departement = departement.parcours.departements.create(nom="Autre département")
    Cours.objects.create(titre="Cours hors périmètre", niveau="Terminale", departement=autre_departement)

    response = client_enseignant_cadre.get(reverse("liste-cours"))

    assert response.status_code == status.HTTP_200_OK
    titres = {c["titre"] for c in response.data["results"]}
    assert titres == {cours.titre}


@pytest.mark.django_db
def test_apprenant_recoit_403(client_apprenant):
    response = client_apprenant.get(reverse("liste-cours"))
    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_admin_parcourt_plus_de_20_cours_page_par_page(client_admin, departement):
    for i in range(25):
        Cours.objects.create(titre=f"Cours {i:02d}", niveau="Terminale", departement=departement)

    page1 = client_admin.get(reverse("liste-cours"), {"tri": "titre"})
    page2 = client_admin.get(reverse("liste-cours"), {"tri": "titre", "page": 2})

    assert page1.data["count"] == 25
    assert len(page1.data["results"]) == 20
    assert len(page2.data["results"]) == 5
    assert page1.data["results"][0]["titre"] == "Cours 00"


@pytest.mark.django_db
def test_recherche_et_filtres(client_admin, cours, departement):
    autre = departement.parcours.departements.create(nom="Langues")
    Cours.objects.create(titre="Anglais", niveau="Première", departement=autre)

    recherche = client_admin.get(reverse("liste-cours"), {"q": "lang"})
    assert [c["titre"] for c in recherche.data["results"]] == ["Anglais"]
    assert recherche.data["results"][0]["departement_nom"] == "Langues"

    par_niveau = client_admin.get(reverse("liste-cours"), {"niveau": "Terminale"})
    assert [c["titre"] for c in par_niveau.data["results"]] == [cours.titre]

    avec_filtres = client_admin.get(reverse("liste-cours"), {"filtres": "1", "q": "zzz"})
    assert avec_filtres.data["count"] == 0
    assert set(avec_filtres.data["filtres"]["niveaux"]) == {"Terminale", "Première"}
    assert {d["nom"] for d in avec_filtres.data["filtres"]["departements"]} == {departement.nom, "Langues"}


@pytest.mark.django_db
def test_enseignant_admin_ne_voit_que_ses_parcours(client_enseignant_admin, user_enseignant_admin, cours, departement):
    from apps.formation.models import Parcours

    departement.parcours.admin = user_enseignant_admin.profile
    departement.parcours.save(update_fields=["admin"])
    ailleurs = Parcours.objects.create(nom="Autre parcours", type_parcours="cursus")
    dept_ailleurs = ailleurs.departements.create(nom="Hors parcours")
    Cours.objects.create(titre="Cours hors parcours", niveau="Terminale", departement=dept_ailleurs)

    response = client_enseignant_admin.get(reverse("liste-cours"))

    assert {c["titre"] for c in response.data["results"]} == {cours.titre}
