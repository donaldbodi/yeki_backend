"""
Tests P2.1 : RepetiteursSearchView doit exiger is_repetiteur=True (validé
par le Service Client) avant d'apparaître dans les résultats de recherche.
"""

import pytest
from django.urls import reverse
from rest_framework import status

from apps.formation.models import Cours
from apps.repetiteurs.models import Repetiteur


@pytest.mark.django_db
def test_enseignant_non_valide_absent_des_resultats(client_apprenant, user_enseignant, cours):
    cours.enseignant_principal = user_enseignant.profile
    cours.matiere = "Maths"
    cours.save(update_fields=["enseignant_principal", "matiere"])
    user_enseignant.profile.is_repetiteur = False
    user_enseignant.profile.save()

    response = client_apprenant.get(reverse("repetiteurs-search"), {"matiere": "Maths"})

    assert response.status_code == status.HTTP_200_OK
    assert response.data["total"] == 0


@pytest.mark.django_db
def test_enseignant_valide_present_dans_les_resultats(client_apprenant, user_enseignant, cours):
    cours.enseignant_principal = user_enseignant.profile
    cours.matiere = "Maths"
    cours.save(update_fields=["enseignant_principal", "matiere"])
    user_enseignant.profile.is_repetiteur = True
    user_enseignant.profile.save()

    response = client_apprenant.get(reverse("repetiteurs-search"), {"matiere": "Maths"})

    assert response.status_code == status.HTTP_200_OK
    assert response.data["total"] == 1


# ── Recherche depuis un cours (`cours_id`), villes, fiches ──────────────────


def _valider(user, **champs):
    profil = user.profile
    profil.is_repetiteur = True
    for nom, valeur in champs.items():
        setattr(profil, nom, valeur)
    profil.save()
    return profil


def _fiche(profil, cours, **champs):
    valeurs = {"ville": "Yaounde", "telephone": "237690000000", "tarif_mensuel": 9000, **champs}
    return Repetiteur.objects.create(enseignant=profil, cours=cours, **valeurs)


def _chercher(client, **params):
    response = client.get(reverse("repetiteurs-search"), params)
    assert response.status_code == status.HTTP_200_OK, response.data
    return response.data


@pytest.mark.django_db
def test_cours_sans_matiere_utilise_son_titre(client_apprenant, user_enseignant, cours):
    cours.enseignants.add(_valider(user_enseignant))

    data = _chercher(client_apprenant, cours_id=cours.id)

    assert data["total"] == 1
    assert data["matiere"] == cours.titre
    assert data["repetiteurs"][0]["matieres"] == [cours.titre]


@pytest.mark.django_db
def test_le_cours_de_depart_compte_meme_si_le_niveau_du_profil_differe(
    client_apprenant, user_enseignant, cours
):
    cours.niveau = "Licence 1"
    cours.save()
    cours.enseignants.add(_valider(user_enseignant))

    assert _chercher(client_apprenant, cours_id=cours.id)["total"] == 1


@pytest.mark.django_db
def test_autre_cours_meme_matiere_filtre_par_niveau(
    client_apprenant, user_enseignant, cours, departement
):
    profil = _valider(user_enseignant)
    autre = Cours.objects.create(titre="COURS test", niveau="Licence 1", departement=departement)
    autre.enseignants.add(profil)
    assert _chercher(client_apprenant, cours_id=cours.id)["total"] == 0

    autre.niveau = "terminale"
    autre.save()
    assert _chercher(client_apprenant, cours_id=cours.id)["total"] == 1


@pytest.mark.django_db
def test_fiche_du_service_client_suffit_sans_affectation_au_cours(
    client_apprenant, user_enseignant, cours
):
    fiche = _fiche(_valider(user_enseignant), cours)

    trouve = _chercher(client_apprenant, cours_id=cours.id)["repetiteurs"]
    assert [(r["ville"], r["tarif"], r["whatsapp"]) for r in trouve] == [
        ("Yaounde", 9000, "+237690000000")
    ]

    fiche.disponible = False
    fiche.save()
    assert _chercher(client_apprenant, cours_id=cours.id)["total"] == 0


@pytest.mark.django_db
def test_ville_de_la_fiche_sans_tenir_compte_des_accents(client_apprenant, user_enseignant, cours):
    _fiche(_valider(user_enseignant, ville="Garoua"), cours, ville="yaounde - Bastos")

    assert _chercher(client_apprenant, cours_id=cours.id, ville="Yaoundé")["total"] == 1
    assert _chercher(client_apprenant, cours_id=cours.id, ville="Garoua")["total"] == 0
    assert _chercher(client_apprenant, cours_id=cours.id, ville="Douala")["total"] == 0


@pytest.mark.django_db
def test_ville_inconnue_classee_apres_la_ville_demandee(
    client_apprenant, user_enseignant, user_enseignant_principal, cours
):
    cours.enseignant_principal = _valider(user_enseignant_principal, ville="Douala")
    cours.save()
    cours.enseignants.add(_valider(user_enseignant, ville=None))
    user_enseignant.first_name = "Aaa"
    user_enseignant.save()

    data = _chercher(client_apprenant, cours_id=cours.id, ville="Douala")

    assert [r["ville"] for r in data["repetiteurs"]] == ["Douala", ""]


@pytest.mark.django_db
def test_sans_matiere_ni_cours_refuse(client_apprenant):
    for params in ({}, {"cours_id": "abc"}, {"cours_id": "999999"}):
        response = client_apprenant.get(reverse("repetiteurs-search"), params)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
