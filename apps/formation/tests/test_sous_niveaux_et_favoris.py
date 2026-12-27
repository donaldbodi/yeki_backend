"""
Sous-niveaux des formations (saisis par le coordonnateur, choisis par
l'apprenant, portés par chaque cours) et favoris / « j'aime » persistants.
"""

import pytest
from django.urls import reverse
from rest_framework import status

from apps.formation.models import ChoixSousNiveau, Cours, Lecon, LeconLike, Module
from apps.formation.services import cours_du_niveau_de, cours_pour_apprenant, nettoyer_sous_niveaux


@pytest.fixture
def formation(departement):
    departement.parcours.type_parcours = "formation"
    departement.parcours.save(update_fields=["type_parcours"])
    departement.est_formation_classique = True
    departement.sous_niveaux = ["Groupe A", "Groupe B"]
    departement.save(update_fields=["est_formation_classique", "sous_niveaux"])
    return departement


@pytest.fixture
def cours_a_b_commun(formation):
    a = Cours.objects.create(titre="Cours A", niveau="Terminale", departement=formation, sous_niveau="Groupe A")
    b = Cours.objects.create(titre="Cours B", niveau="Terminale", departement=formation, sous_niveau="Groupe B")
    commun = Cours.objects.create(titre="Commun", niveau="Terminale", departement=formation)
    return a, b, commun


def test_nettoyer_sous_niveaux():
    assert nettoyer_sous_niveaux(["  Groupe  A ", "groupe a", "", "B"]) == ["Groupe A", "B"]
    assert nettoyer_sous_niveaux("x") == ["x"]
    assert nettoyer_sous_niveaux(None) == []


@pytest.mark.django_db
def test_sans_choix_aucun_cours(user_apprenant, cours_a_b_commun, formation):
    assert list(cours_pour_apprenant(formation, user_apprenant.profile)) == []
    assert not cours_du_niveau_de(user_apprenant, cours_a_b_commun[2])


@pytest.mark.django_db
def test_choix_filtre_les_cours(client_apprenant, user_apprenant, cours_a_b_commun, formation):
    a, b, commun = cours_a_b_commun
    reponse = client_apprenant.post(
        reverse("choisir-sous-niveau", args=[formation.pk]), {"sous_niveau": "groupe a"}, format="json"
    )
    assert reponse.status_code == status.HTTP_200_OK
    assert reponse.data["mon_sous_niveau"] == "Groupe A"
    titres = {c.titre for c in cours_pour_apprenant(formation, user_apprenant.profile)}
    assert titres == {"Cours A", "Commun"}
    assert cours_du_niveau_de(user_apprenant, a)
    assert not cours_du_niveau_de(user_apprenant, b)


@pytest.mark.django_db
def test_choix_hors_liste_refuse(client_apprenant, formation):
    reponse = client_apprenant.post(
        reverse("choisir-sous-niveau", args=[formation.pk]), {"sous_niveau": "Groupe Z"}, format="json"
    )
    assert reponse.status_code == status.HTTP_400_BAD_REQUEST
    assert not ChoixSousNiveau.objects.exists()


@pytest.mark.django_db
def test_detail_apprenant_expose_les_sous_niveaux(client_apprenant, formation, cours_a_b_commun):
    reponse = client_apprenant.get(reverse("apprenant-departement-detail", args=[formation.pk]))
    assert reponse.status_code == status.HTTP_200_OK
    assert reponse.data["sous_niveaux"] == ["Groupe A", "Groupe B"]
    assert reponse.data["mon_sous_niveau"] is None
    assert reponse.data["cours"] == []


@pytest.mark.django_db
def test_creation_cours_exige_un_sous_niveau(client_enseignant_cadre, user_enseignant_cadre, formation):
    formation.cadre = user_enseignant_cadre.profile
    formation.save(update_fields=["cadre"])
    url = reverse("cours-create")
    base = {"titre": "Nouveau", "niveau": "Terminale", "departement": formation.pk}

    assert client_enseignant_cadre.post(url, base, format="json").status_code == 400
    reponse = client_enseignant_cadre.post(url, {**base, "sous_niveau": "groupe b"}, format="json")
    assert reponse.status_code == status.HTTP_201_CREATED
    assert Cours.objects.get(titre="Nouveau").sous_niveau == "Groupe B"


@pytest.mark.django_db
def test_favori_cours_persistant_et_compte(client_apprenant, cours):
    url = reverse("cours-favori", args=[cours.pk])
    assert client_apprenant.post(url).data == {"en_favori": True, "nb_favoris": 1}
    detail = client_apprenant.get(reverse("cours-modifier-cadre", args=[cours.pk]))
    assert detail.status_code == status.HTTP_200_OK
    assert detail.data["en_favori"] is True
    assert client_apprenant.post(url).data == {"en_favori": False, "nb_favoris": 0}


@pytest.mark.django_db
def test_likes_et_favoris_des_lecons_dans_la_liste(client_apprenant, user_apprenant, cours):
    module = Module.objects.create(cours=cours, titre="M1", ordre=1)
    lecon = Lecon.objects.create(cours=cours, module=module, titre="L1")
    LeconLike.objects.create(user=user_apprenant, lecon=lecon)
    client_apprenant.post(reverse("lecon-favori", args=[lecon.pk]))

    reponse = client_apprenant.get(reverse("cours-modules", args=[cours.pk]))

    assert reponse.status_code == status.HTTP_200_OK
    donnees = reponse.data["results"][0]["lecons"][0]
    assert donnees["aime"] is True and donnees["nb_likes"] == 1
    assert donnees["en_favori"] is True and donnees["nb_favoris"] == 1
