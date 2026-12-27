"""
Profils enseignants multiples : un enseignant crée un profil lié (même
e-mail, téléphone, mot de passe), en attente de validation ; une fois activé,
la connexion propose de choisir et « Changer de profil » bascule sans mot de
passe.
"""

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status


@pytest.mark.django_db
def test_creer_un_profil_lie_en_attente(client_enseignant_cadre, user_enseignant_cadre):
    reponse = client_enseignant_cadre.post(
        reverse("ajouter-profil-enseignant"), {"username": "cadre_bis"}, format="json"
    )

    assert reponse.status_code == status.HTTP_201_CREATED
    assert reponse.data["compte"]["en_attente"] is True
    nouveau = User.objects.get(username="cadre_bis")
    assert nouveau.email == user_enseignant_cadre.email
    assert nouveau.check_password("Test1234!")
    assert nouveau.profile.user_type == "enseignant"
    assert nouveau.profile.is_active is False
    assert nouveau.profile.groupe_comptes == User.objects.get(pk=user_enseignant_cadre.pk).profile.groupe_comptes

    # Un seul profil en attente à la fois.
    second = client_enseignant_cadre.post(
        reverse("ajouter-profil-enseignant"), {"username": "cadre_ter"}, format="json"
    )
    assert second.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_reserve_aux_enseignants(client_apprenant):
    reponse = client_apprenant.post(reverse("ajouter-profil-enseignant"), {"username": "x_bis"}, format="json")
    assert reponse.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_connexion_ignore_le_profil_en_attente_puis_propose_le_choix(
    api_client, client_enseignant_cadre, user_enseignant_cadre
):
    client_enseignant_cadre.post(reverse("ajouter-profil-enseignant"), {"username": "cadre_bis"}, format="json")
    identifiants = {"identifier": user_enseignant_cadre.email, "password": "Test1234!"}

    # Profil en attente : connexion directe au profil actif.
    reponse = api_client.post(reverse("login"), identifiants, format="json")
    assert reponse.status_code == status.HTTP_200_OK
    assert reponse.data["role"] == "enseignant_cadre"

    # Profil validé en enseignant principal : choix proposé.
    bis = User.objects.get(username="cadre_bis").profile
    bis.is_active = True
    bis.user_type = "enseignant_principal"
    bis.save(update_fields=["is_active", "user_type"])
    reponse = api_client.post(reverse("login"), identifiants, format="json")
    assert reponse.data["choix_compte"] is True
    assert {c["role"] for c in reponse.data["comptes"]} == {"enseignant_cadre", "enseignant_principal"}

    # Bascule sans mot de passe depuis la session ouverte.
    bascule = client_enseignant_cadre.post(
        reverse("changer-compte"), {"compte_id": bis.user_id}, format="json"
    )
    assert bascule.status_code == status.HTTP_200_OK
    assert bascule.data["role"] == "enseignant_principal"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "role", ["enseignant", "enseignant_principal", "enseignant_cadre", "enseignant_admin", "admin"]
)
def test_tous_les_roles_enseignants_creent_un_enseignant_secondaire(role):
    """Coordonnateur (enseignant_admin), cadre, principal ou enseignant : le
    nouveau compte naît toujours enseignant secondaire (« enseignant »)."""
    from rest_framework.authtoken.models import Token
    from rest_framework.test import APIClient

    from apps.accounts.models import Profile

    user = User.objects.create_user(username=f"{role}_x", email=f"{role}@yeki.test", password="Test1234!")
    Profile.objects.create(user=user, user_type=role, is_active=True)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=user).key}")

    reponse = client.post(reverse("ajouter-profil-enseignant"), {"username": f"{role}_bis"}, format="json")

    assert reponse.status_code == status.HTTP_201_CREATED
    nouveau = User.objects.get(username=f"{role}_bis").profile
    assert nouveau.user_type == "enseignant"
    assert "enseignant secondaire" in reponse.data["detail"]
