"""Comptes liés : changement de niveau, choix du compte, propagation."""

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.accounts.models import Profile
from apps.formation.models import Departement


def _client(user):
    token, _ = Token.objects.get_or_create(user=user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return client


@pytest.fixture
def apprenant(user_apprenant, parcours):
    profil = user_apprenant.profile
    profil.cursus = parcours.nom
    profil.phone = "699123456"
    profil.save()
    return user_apprenant


def _changer_niveau(client, parcours, departement, niveau="Licence 1", username="apprenant_l1", **extra):
    donnees = {
        "username": username,
        "parcours": parcours.id,
        "departement": departement.id,
        "niveau": niveau,
        **extra,
    }
    return client.post(reverse("changer-niveau"), donnees, format="json")


def _connexion(identifiant, mot_de_passe="Test1234!", **extra):
    return APIClient().post(
        reverse("login"), {"identifier": identifiant, "password": mot_de_passe, **extra}, format="json"
    )


@pytest.mark.django_db
def test_changer_niveau_cree_un_compte_lie(apprenant, parcours, departement):
    reponse = _changer_niveau(_client(apprenant), parcours, departement, name="Awa Ngono")
    assert reponse.status_code == 201, reponse.data

    nouveau = User.objects.get(username="apprenant_l1")
    assert nouveau.email == apprenant.email
    assert nouveau.check_password("Test1234!")
    assert nouveau.profile.phone == "699123456"
    assert nouveau.profile.niveau == "Licence 1"
    assert nouveau.profile.user_type == "apprenant" and nouveau.profile.is_active
    apprenant.refresh_from_db()
    assert apprenant.profile.niveau == "Terminale"  # l'ancien compte est intact
    assert apprenant.profile.groupe_comptes == nouveau.profile.groupe_comptes
    assert apprenant.first_name == nouveau.first_name == "Awa"


@pytest.mark.django_db
def test_changer_niveau_refuse_meme_niveau_et_username_pris(apprenant, parcours, departement):
    client = _client(apprenant)
    assert _changer_niveau(client, parcours, departement, niveau="Terminale").status_code == 400
    assert _changer_niveau(client, parcours, departement, username="apprenant_test").status_code == 400
    assert _changer_niveau(client, parcours, departement).status_code == 201
    # Un compte existe déjà à ce niveau dans le groupe.
    assert _changer_niveau(client, parcours, departement, username="autre").status_code == 400


@pytest.mark.django_db
def test_changer_niveau_departement_hors_parcours(apprenant, parcours):
    from apps.formation.models import Parcours

    autre = Departement.objects.create(
        nom="Ailleurs", parcours=Parcours.objects.create(nom="Autre", type_parcours="cursus")
    )
    assert _changer_niveau(_client(apprenant), parcours, autre).status_code == 400


@pytest.mark.django_db
def test_changer_niveau_reserve_aux_apprenants(client_enseignant, parcours, departement):
    assert _changer_niveau(client_enseignant, parcours, departement).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("identifiant", ["apprenant_test@yeki.test", "699123456"])
def test_connexion_propose_le_choix_du_compte(apprenant, parcours, departement, identifiant):
    _changer_niveau(_client(apprenant), parcours, departement)
    nouveau = User.objects.get(username="apprenant_l1")

    reponse = _connexion(identifiant)
    assert reponse.status_code == 200, reponse.data
    assert reponse.data["choix_compte"] is True
    assert {c["id"] for c in reponse.data["comptes"]} == {apprenant.id, nouveau.id}

    reponse = _connexion(identifiant, compte_id=nouveau.id)
    assert reponse.status_code == 200
    assert reponse.data["user"]["id"] == nouveau.id and reponse.data["token"]

    # Le nom d'utilisateur, lui, désigne un seul compte.
    assert _connexion("apprenant_l1").data["user"]["id"] == nouveau.id
    # Mauvais mot de passe : aucun compte révélé.
    assert _connexion(identifiant, "faux").status_code == 400


@pytest.mark.django_db
def test_connexion_compte_id_hors_identifiant_refuse(apprenant, user_enseignant):
    reponse = _connexion("699123456", compte_id=user_enseignant.id)
    assert reponse.status_code == 400


@pytest.mark.django_db
def test_lister_et_changer_de_compte(apprenant, parcours, departement, user_enseignant):
    client = _client(apprenant)
    _changer_niveau(client, parcours, departement)
    nouveau = User.objects.get(username="apprenant_l1")

    comptes = client.get(reverse("comptes-lies")).data["comptes"]
    assert [(c["id"], c["actuel"]) for c in comptes] == [(apprenant.id, True), (nouveau.id, False)]

    reponse = client.post(reverse("changer-compte"), {"compte_id": nouveau.id}, format="json")
    assert reponse.status_code == 200
    assert reponse.data["token"] == Token.objects.get(user=nouveau).key
    # Un compte hors du groupe est introuvable.
    reponse = client.post(reverse("changer-compte"), {"compte_id": user_enseignant.id}, format="json")
    assert reponse.status_code == 404


@pytest.mark.django_db
def test_modification_du_profil_propagee(apprenant, parcours, departement):
    client = _client(apprenant)
    _changer_niveau(client, parcours, departement)
    reponse = client.patch(
        reverse("profil-update"),
        {"first_name": "Paul", "email": "paul@yeki.test", "phone": "677000111", "date_naissance": "2005-03-04"},
        format="json",
    )
    assert reponse.status_code == 200, reponse.data
    nouveau = User.objects.get(username="apprenant_l1")
    assert nouveau.first_name == "Paul" and nouveau.email == "paul@yeki.test"
    assert nouveau.profile.phone == "677000111"
    assert str(nouveau.profile.date_naissance) == "2005-03-04"
    assert nouveau.profile.niveau == "Licence 1"  # le niveau reste propre au compte


@pytest.mark.django_db
def test_telephone_d_un_autre_groupe_refuse(apprenant, user_enseignant):
    reponse = _client(user_enseignant).patch(
        reverse("profil-update"), {"phone": "699123456"}, format="json"
    )
    assert reponse.status_code == 400


@pytest.mark.django_db
def test_changement_mot_de_passe_propage(apprenant, parcours, departement):
    client = _client(apprenant)
    _changer_niveau(client, parcours, departement)
    nouveau = User.objects.get(username="apprenant_l1")
    Token.objects.get_or_create(user=nouveau)
    reponse = client.post(
        reverse("change-password"),
        {"old_password": "Test1234!", "new_password": "Nouveau999!"},
        format="json",
    )
    assert reponse.status_code == 200, reponse.data
    nouveau.refresh_from_db()
    assert nouveau.check_password("Nouveau999!")
    assert not Token.objects.filter(user=nouveau).exists()


@pytest.mark.django_db
def test_inscription_directe_refuse_email_ou_telephone_deja_utilise(apprenant):
    from apps.accounts.serializers import RegisterSerializer

    serializer = RegisterSerializer()
    with pytest.raises(Exception, match="déjà utilis"):
        serializer.validate_phone("699123456")
    with pytest.raises(Exception, match="déjà utilis"):
        serializer.validate_email("apprenant_test@yeki.test")


@pytest.mark.django_db
def test_reinitialisation_avec_comptes_lies(apprenant, parcours, departement, api_client):
    _changer_niveau(_client(apprenant), parcours, departement)
    assert Profile.objects.filter(groupe_comptes__isnull=False).count() == 2
    reponse = api_client.post(
        reverse("forgot-password"), {"email": "apprenant_test@yeki.test"}, format="json"
    )
    assert reponse.status_code == 200
