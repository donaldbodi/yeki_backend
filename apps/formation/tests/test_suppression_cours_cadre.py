"""
Suppression d'un cours par l'enseignant cadre de son département :
irréversible, donc confirmée par le titre exact du cours ; efface aussi les
leçons, la progression et les devoirs liés.
"""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from apps.core.models import HistoriqueActivite
from apps.evaluation.models import Devoir
from apps.formation.models import Cours, Lecon, ProgressionLecon


@pytest.fixture
def cours_du_cadre(cours, departement, user_enseignant_cadre):
    departement.cadre = user_enseignant_cadre.profile
    departement.save(update_fields=["cadre"])
    return cours


def _url(cours):
    return reverse("cours-supprimer-cadre", args=[cours.pk])


@pytest.mark.django_db
def test_bilan_avant_suppression(client_enseignant_cadre, cours_du_cadre, user_apprenant):
    lecon = Lecon.objects.create(titre="Leçon 1", cours=cours_du_cadre, description="")
    ProgressionLecon.objects.create(apprenant=user_apprenant, cours=cours_du_cadre, lecon=lecon)

    response = client_enseignant_cadre.get(_url(cours_du_cadre))

    assert response.status_code == status.HTTP_200_OK
    assert response.data["nb_lecons"] == 1
    assert response.data["nb_apprenants_en_cours"] == 1


@pytest.mark.django_db
def test_suppression_refusee_sans_titre_exact(client_enseignant_cadre, cours_du_cadre):
    response = client_enseignant_cadre.delete(
        _url(cours_du_cadre), {"confirmation": "cours test"}, format="json"
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert Cours.objects.filter(pk=cours_du_cadre.pk).exists()


@pytest.mark.django_db
def test_suppression_efface_le_cours_et_son_contenu(
    client_enseignant_cadre, cours_du_cadre, user_apprenant
):
    lecon = Lecon.objects.create(titre="Leçon 1", cours=cours_du_cadre, description="")
    ProgressionLecon.objects.create(apprenant=user_apprenant, cours=cours_du_cadre, lecon=lecon)
    Devoir.objects.create(
        titre="Devoir",
        enonce="…",
        date_limite=timezone.now() + timedelta(days=7),
        cours_lie=cours_du_cadre,
    )

    response = client_enseignant_cadre.delete(
        _url(cours_du_cadre), {"confirmation": " Cours Test "}, format="json"
    )

    assert response.status_code == status.HTTP_200_OK
    assert not Cours.objects.filter(pk=cours_du_cadre.pk).exists()
    assert not Lecon.objects.filter(pk=lecon.pk).exists()
    assert not Devoir.objects.filter(titre="Devoir").exists()
    assert HistoriqueActivite.objects.filter(action="course_deleted").exists()


@pytest.mark.django_db
def test_cadre_d_un_autre_departement_refuse(client_enseignant_cadre, cours):
    response = client_enseignant_cadre.delete(
        _url(cours), {"confirmation": cours.titre}, format="json"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert Cours.objects.filter(pk=cours.pk).exists()


@pytest.mark.django_db
def test_enseignant_principal_refuse(client_enseignant_principal, cours):
    response = client_enseignant_principal.delete(
        _url(cours), {"confirmation": cours.titre}, format="json"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
