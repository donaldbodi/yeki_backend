"""« Mes formations » / « Mes prépas concours » : liste, ajout, masquage, retrait."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.formation.models import Cours, DemandeAccesFormation, Departement, DepartementSuivi, Parcours
from apps.paiement.models import AbonnementPremium

URL = "/api/apprenant/mes-departements/"


@pytest.fixture
def formation(db):
    parcours = Parcours.objects.create(nom="Formations", type_parcours="formation")
    return Departement.objects.create(nom="Couture", parcours=parcours, est_formation_metier=True)


@pytest.fixture
def prepa(db):
    parcours = Parcours.objects.create(nom="Prépas", type_parcours="prepa")
    return Departement.objects.create(nom="ENS", parcours=parcours, est_prepa_concours=True)


@pytest.mark.django_db
def test_listes_formation_et_prepa_separees(client_apprenant, formation, prepa):
    assert client_apprenant.post(URL, {"departement_id": formation.id}, format="json").status_code == 201
    assert client_apprenant.post(URL, {"departement_id": prepa.id}, format="json").status_code == 201

    formations = client_apprenant.get(URL, {"type": "formation"}).data
    prepas = client_apprenant.get(URL, {"type": "prepa"}).data
    assert [d["id"] for d in formations] == [formation.id]
    assert [d["id"] for d in prepas] == [prepa.id]
    assert formations[0]["suivi"] is True and formations[0]["masque"] is False
    assert client_apprenant.get(URL).status_code == 400


@pytest.mark.django_db
def test_cursus_refuse_et_niveau_hors_profil_refuse(client_apprenant, departement, formation):
    # `departement` (fixture) est un cursus : ni formation ni prépa.
    assert client_apprenant.post(URL, {"departement_id": departement.id}, format="json").status_code == 404
    formation.niveaux_accessibles = "Licence 1"
    formation.save()
    assert client_apprenant.post(URL, {"departement_id": formation.id}, format="json").status_code == 403


@pytest.mark.django_db
def test_masquer_garde_tout_et_reajouter_reaffiche(client_apprenant, user_apprenant, formation):
    client_apprenant.post(URL, {"departement_id": formation.id}, format="json")
    AbonnementPremium.objects.create(
        utilisateur=user_apprenant,
        departement=formation,
        type_abonnement="mensuel",
        fin=timezone.now() + timedelta(days=30),
    )
    reponse = client_apprenant.patch(f"{URL}{formation.id}/", {"masque": True}, format="json")
    assert reponse.status_code == 200
    assert client_apprenant.get(URL, {"type": "formation"}).data[0]["masque"] is True
    assert AbonnementPremium.objects.filter(utilisateur=user_apprenant, departement=formation).exists()

    assert client_apprenant.post(URL, {"departement_id": formation.id}, format="json").status_code == 200
    assert DepartementSuivi.objects.get(apprenant=user_apprenant, departement=formation).masque is False


@pytest.mark.django_db
def test_retirer_fait_perdre_abonnements_et_acces(client_apprenant, user_apprenant, formation, prepa):
    client_apprenant.post(URL, {"departement_id": formation.id}, format="json")
    client_apprenant.post(URL, {"departement_id": prepa.id}, format="json")
    for dept in (formation, prepa):
        AbonnementPremium.objects.create(
            utilisateur=user_apprenant,
            departement=dept,
            type_abonnement="annuel",
            fin=timezone.now() + timedelta(days=365),
        )
    formation.apprenants_autorises.add(user_apprenant)
    DemandeAccesFormation.objects.create(apprenant=user_apprenant, departement=formation)

    assert client_apprenant.delete(f"{URL}{formation.id}/").status_code == 204

    assert not DepartementSuivi.objects.filter(apprenant=user_apprenant, departement=formation).exists()
    assert not AbonnementPremium.objects.filter(utilisateur=user_apprenant, departement=formation).exists()
    assert not formation.apprenants_autorises.filter(pk=user_apprenant.pk).exists()
    assert not DemandeAccesFormation.objects.filter(apprenant=user_apprenant, departement=formation).exists()
    # L'autre liste n'est pas touchée.
    assert AbonnementPremium.objects.filter(utilisateur=user_apprenant, departement=prepa).exists()
    assert DepartementSuivi.objects.filter(apprenant=user_apprenant, departement=prepa).exists()


@pytest.mark.django_db
def test_catalogue_signale_ce_qui_est_deja_dans_ma_liste(client_apprenant, formation):
    client_apprenant.post(URL, {"departement_id": formation.id}, format="json")
    reponse = client_apprenant.get("/api/apprenant/formations/")
    assert reponse.status_code == 200
    resultats = reponse.data["results"] if isinstance(reponse.data, dict) else reponse.data
    assert [(d["id"], d["suivi"]) for d in resultats] == [(formation.id, True)]


@pytest.mark.django_db
def test_cours_par_contexte(client_apprenant, formation, prepa):
    """Formation : tous ses cours. Prépa : ceux du niveau de l'apprenant (Terminale)."""
    Cours.objects.create(titre="Coupe débutant", niveau="Débutant", departement=formation)
    Cours.objects.create(titre="Coupe avancée", niveau="Avancé", departement=formation)
    Cours.objects.create(titre="Maths Tle", niveau="Terminale", departement=prepa)
    Cours.objects.create(titre="Maths L1", niveau="Licence 1", departement=prepa)

    cours_formation = client_apprenant.get(f"/api/apprenant/departement/{formation.id}/").data["cours"]
    assert sorted(c["title"] for c in cours_formation) == ["Coupe avancée", "Coupe débutant"]

    cours_prepa = client_apprenant.get(f"/api/apprenant/departement/{prepa.id}/").data["cours"]
    assert [c["title"] for c in cours_prepa] == ["Maths Tle"]


@pytest.mark.django_db
def test_reserve_aux_apprenants(client_enseignant, formation):
    assert client_enseignant.get(URL, {"type": "formation"}).status_code == 403
