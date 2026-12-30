"""
Apprenants comptés par niveau : un élève de Terminale C ne compte que pour
les cours de Terminale C de son département, jamais pour ceux des autres
Terminales (décision produit, voir apps/formation/statistiques.py).
"""

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from apps.accounts.models import Profile
from apps.formation.models import ChoixSousNiveau, Cours, Departement, Parcours
from apps.formation.statistiques import (
    apprenants_et_inscrits_cours,
    stats_cours,
    stats_departements,
)


def _eleve(username, departement, niveau):
    user = User.objects.create_user(username=username, password="Test1234!")
    Profile.objects.create(user=user, user_type="apprenant", departement=departement, niveau=niveau, is_active=True)
    return user


@pytest.fixture
def terminales(db):
    parcours = Parcours.objects.create(nom="Cursus Terminales", type_parcours="cursus")
    dept = Departement.objects.create(nom="Terminales", parcours=parcours)
    cours = {
        niveau: Cours.objects.create(titre=f"Maths {niveau}", niveau=niveau, departement=dept)
        for niveau in ("Terminale C", "Terminale D", "Terminale A4")
    }
    return dept, cours


@pytest.mark.django_db
def test_eleve_compte_seulement_dans_son_niveau(terminales):
    dept, cours = terminales
    _eleve("eleve_tc", dept, "Terminale C")

    stats = stats_cours(list(cours.values()))

    assert stats[cours["Terminale C"].pk]["nb_apprenants"] == 1
    assert stats[cours["Terminale D"].pk]["nb_apprenants"] == 0
    assert stats[cours["Terminale A4"].pk]["nb_apprenants"] == 0
    # Le département, lui, compte l'élève une fois.
    assert stats_departements([dept.pk])[dept.pk]["nb_apprenants"] == 1


@pytest.mark.django_db
def test_changement_de_niveau_est_un_autre_eleve(terminales):
    dept, cours = terminales
    _eleve("eleve_tc", dept, "Terminale C")
    _eleve("eleve_td", dept, "Terminale D")  # nouveau compte après changement de niveau

    stats = stats_cours(list(cours.values()))

    assert stats[cours["Terminale C"].pk]["nb_apprenants"] == 1
    assert stats[cours["Terminale D"].pk]["nb_apprenants"] == 1
    assert stats_departements([dept.pk])[dept.pk]["nb_apprenants"] == 2


@pytest.mark.django_db
def test_enseignant_de_plusieurs_terminales_compte_les_eleves_distincts(terminales):
    dept, cours = terminales
    _eleve("eleve_tc", dept, "Terminale C")
    _eleve("eleve_tc2", dept, "Terminale C")

    ids = [cours["Terminale C"].pk, cours["Terminale D"].pk]
    assert apprenants_et_inscrits_cours(ids) == (2, 0)
    assert apprenants_et_inscrits_cours([cours["Terminale D"].pk]) == (0, 0)


@pytest.mark.django_db
def test_formation_a_sous_niveaux_compte_par_sous_niveau(db):
    parcours = Parcours.objects.create(nom="Formations", type_parcours="formation")
    dept = Departement.objects.create(
        nom="Couture", parcours=parcours, est_formation_metier=True, sous_niveaux=["Débutant", "Avancé"]
    )
    debutant = Cours.objects.create(titre="Bases", niveau="", sous_niveau="Débutant", departement=dept)
    avance = Cours.objects.create(titre="Patrons", niveau="", sous_niveau="Avancé", departement=dept)
    commun = Cours.objects.create(titre="Sécurité", niveau="", sous_niveau="", departement=dept)
    eleve = _eleve("eleve_couture", dept, "")
    ChoixSousNiveau.objects.create(apprenant=eleve, departement=dept, sous_niveau="Débutant")

    stats = stats_cours([debutant, avance, commun])

    assert stats[debutant.pk]["nb_apprenants"] == 1
    assert stats[avance.pk]["nb_apprenants"] == 0
    assert stats[commun.pk]["nb_apprenants"] == 1


@pytest.mark.django_db
def test_liste_des_cours_admin_par_niveau(client_admin, terminales):
    dept, cours = terminales
    _eleve("eleve_tc", dept, "Terminale C")

    reponse = client_admin.get(reverse("liste-cours"), {"page_size": 100})

    par_titre = {c["titre"]: c for c in reponse.data["results"]}
    assert par_titre["Maths Terminale C"]["nb_apprenants"] == 1
    assert par_titre["Maths Terminale D"]["nb_apprenants"] == 0
