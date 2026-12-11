"""Départements du cursus : ajout, changement du département actif, retrait."""

import pytest

from apps.formation.models import Cours, Departement, DepartementSuivi

URL = "/api/apprenant/mon-cursus/"


@pytest.fixture
def apprenant(user_apprenant, parcours):
    profil = user_apprenant.profile
    profil.cursus = parcours.nom
    profil.save(update_fields=["cursus"])
    return user_apprenant


@pytest.fixture
def technique(parcours):
    return Departement.objects.create(nom="Technique", parcours=parcours)


@pytest.mark.django_db
def test_liste_suivis_et_disponibles(apprenant, client_apprenant, departement, technique):
    donnees = client_apprenant.get(URL).data
    assert [(d["id"], d["actif"]) for d in donnees["suivis"]] == [(departement.id, True)]
    assert [d["id"] for d in donnees["disponibles"]] == [technique.id]
    assert donnees["niveau"] == "Terminale"


@pytest.mark.django_db
def test_ajouter_puis_activer_sans_toucher_au_niveau(apprenant, client_apprenant, departement, technique, cours):
    Cours.objects.create(titre="Électricité", niveau="Terminale", departement=technique)
    assert client_apprenant.post(URL, {"departement_id": technique.id}, format="json").status_code == 201

    titres = [c["title"] for c in client_apprenant.get("/api/apprenant/cursus/").data["results"]]
    assert titres == ["Cours Test"]

    reponse = client_apprenant.post(f"{URL}activer/", {"departement_id": technique.id}, format="json")
    assert reponse.status_code == 200
    apprenant.profile.refresh_from_db()
    assert apprenant.profile.departement_id == technique.id
    assert apprenant.profile.niveau == "Terminale"
    titres = [c["title"] for c in client_apprenant.get("/api/apprenant/cursus/").data["results"]]
    assert titres == ["Électricité"]
    # Les deux départements restent suivis.
    assert DepartementSuivi.objects.filter(apprenant=apprenant).count() == 2


@pytest.mark.django_db
def test_activer_exige_un_departement_suivi(apprenant, client_apprenant, departement, technique):
    reponse = client_apprenant.post(f"{URL}activer/", {"departement_id": technique.id}, format="json")
    assert reponse.status_code == 400


@pytest.mark.django_db
def test_departement_d_un_autre_parcours_refuse(apprenant, client_apprenant, departement):
    from apps.formation.models import Parcours

    autre = Departement.objects.create(
        nom="Ailleurs", parcours=Parcours.objects.create(nom="Autre", type_parcours="cursus")
    )
    assert client_apprenant.post(URL, {"departement_id": autre.id}, format="json").status_code == 404


@pytest.mark.django_db
def test_retrait_refuse_pour_le_departement_actif(apprenant, client_apprenant, departement, technique):
    client_apprenant.get(URL)  # crée le suivi du département actif
    client_apprenant.post(URL, {"departement_id": technique.id}, format="json")
    assert client_apprenant.delete(f"/api/apprenant/mes-departements/{departement.id}/").status_code == 400
    assert client_apprenant.delete(f"/api/apprenant/mes-departements/{technique.id}/").status_code == 204
