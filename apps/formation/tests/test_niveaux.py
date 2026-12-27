"""Table Niveau (niveaux du Cameroun) et listes de niveaux exposées par l'API."""

import pytest
from django.urls import reverse

from apps.formation.models import Cours, Niveau


@pytest.mark.django_db
def test_table_pre_remplie_de_la_6eme_au_master_2():
    noms = list(Niveau.objects.values_list("nom", flat=True))
    assert noms[0] == "Sixième"
    assert noms[-1] == "Master 2"
    for nom in ("Terminale", "Form 1", "Upper Sixth", "Terminale technique", "Form 5 Technical", "Licence 3"):
        assert nom in noms
    sections = set(Niveau.objects.values_list("section", flat=True))
    assert {"francophone_general", "francophone_technique", "anglophone_general", "anglophone_technique", "superieur"} <= sections


@pytest.mark.django_db
def test_liste_de_reference_dans_l_ordre(client_apprenant, departement):
    Cours.objects.create(titre="Ancien", niveau="Tle C", departement=departement)
    reponse = client_apprenant.get(reverse("liste-niveaux"))
    assert reponse.status_code == 200
    assert reponse.data[0] == "Sixième"
    # « Terminale » et « 1ère », trop vagues, sont remplacés par les séries.
    assert reponse.data.index("Troisième") < reponse.data.index("Terminale C") < reponse.data.index("Licence 1")
    assert "Terminale" not in reponse.data
    # Un niveau d'ancien cours absent de la table n'est jamais perdu.
    assert "Tle C" in reponse.data


@pytest.mark.django_db
def test_niveaux_d_un_departement_suivent_ses_cours(api_client, departement):
    for niveau in ("Licence 1", "Troisième", "Terminale"):
        Cours.objects.create(titre=f"Cours {niveau}", niveau=niveau, departement=departement)
    reponse = api_client.get(f"/api/departements/{departement.id}/niveaux/")
    assert reponse.status_code == 200
    assert reponse.data == ["Troisième", "Terminale", "Licence 1"]


@pytest.mark.django_db
def test_noms_sans_abreviation_et_licence_3():
    noms = list(Niveau.objects.filter(actif=True).values_list("nom", flat=True))
    assert noms[:4] == ["Sixième", "Cinquième", "Quatrième", "Troisième"]
    for nom in ("Seconde A", "Seconde AC", "Première A5", "Première SH", "Terminale ABI", "Terminale AC", "Licence 3"):
        assert nom in noms
    assert not [n for n in noms if "(2nde" in n or "(1ère" in n or "(Tle" in n or n in ("6ème", "5ème", "4ème", "3ème")]


@pytest.mark.django_db
def test_renommage_recopie_dans_cours_profils_et_departements(departement, user_apprenant):
    from importlib import import_module

    from django.apps import apps as registre

    migration = import_module("apps.formation.migrations.0015_niveaux_noms_complets")
    # On remet l'état d'avant la migration, puis on la rejoue.
    migration.retour(registre, None)
    assert Niveau.objects.filter(nom="Terminale C (Tle C)").exists()
    cours = Cours.objects.create(titre="Maths", niveau="Terminale C (Tle C)", departement=departement)
    departement.niveaux_accessibles = "6ème, Terminale C (Tle C),Licence 1"
    departement.save()
    profil = user_apprenant.profile
    profil.niveau = "Première A1 (1ère A1)"
    profil.save()
    migration.aller(registre, None)
    cours.refresh_from_db()
    departement.refresh_from_db()
    assert cours.niveau == "Terminale C"
    assert departement.niveaux_accessibles == "Sixième,Terminale C,Licence 1"
    profil.refresh_from_db()
    assert profil.niveau == "Première A1"
    assert not Niveau.objects.filter(nom__contains="(").exclude(section="francophone_technique").exists()
