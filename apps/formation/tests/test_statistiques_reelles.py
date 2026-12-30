"""
Statistiques réelles des enseignants (apps/formation/statistiques.py) :
apprenants = élèves rattachés au département (gratuits compris) ; inscrits =
abonnement en cours. Les compteurs de leçons et de devoirs sont recalculés.
"""

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from apps.accounts.models import Profile
from apps.formation.models import Departement, DepartementSuivi, Lecon, Module
from apps.formation.statistiques import apprenants_et_inscrits, stats_cours, stats_departements


def _eleve(nom, departement=None, niveau=""):
    u = User.objects.create_user(username=nom, password="x")
    Profile.objects.create(user=u, user_type="apprenant", departement=departement, niveau=niveau, is_active=True)
    return u


@pytest.mark.django_db
def test_apprenants_rattaches_et_inscrits_abonnes(departement, cours, user_apprenant, user_apprenant_premium):
    autre = Departement.objects.create(nom="Autre", parcours=departement.parcours)
    # Même niveau que le cours : il le suit (un élève d'un autre niveau ne
    # compte pas pour ce cours, voir test_stats_par_niveau.py).
    suiveur = _eleve("suiveur", departement=autre, niveau="Terminale")
    DepartementSuivi.objects.create(apprenant=suiveur, departement=departement)
    masque = _eleve("masque", departement=autre)
    DepartementSuivi.objects.create(apprenant=masque, departement=departement, masque=True)
    _eleve("ailleurs", departement=autre)

    s = stats_departements([departement.pk])[departement.pk]
    # apprenant + premium (rattachés) + suiveur ; le masqué et « ailleurs » non.
    assert s["nb_apprenants"] == 3
    assert s["nb_inscrits"] == 1
    assert stats_cours([cours])[cours.pk]["nb_apprenants"] == 3

    # Rattaché à deux départements : compté une seule fois.
    assert apprenants_et_inscrits([departement.pk, autre.pk]) == (5, 1)


@pytest.mark.django_db
def test_compteurs_lecons_et_devoirs_recalcules(cours, devoir):
    module = Module.objects.create(cours=cours, titre="M", ordre=1)
    l1 = Lecon.objects.create(module=module, cours=cours, titre="L1", description="d")
    Lecon.objects.create(module=module, cours=cours, titre="L2", description="d")
    cours.refresh_from_db()
    assert cours.nb_lecons == 2
    l1.delete()
    cours.refresh_from_db()
    assert cours.nb_lecons == 1
    module.delete()  # cascade
    cours.refresh_from_db()
    assert cours.nb_lecons == 0

    cours.refresh_from_db()
    assert cours.nb_devoirs == 1
    devoir.delete()
    cours.refresh_from_db()
    assert cours.nb_devoirs == 0


@pytest.mark.django_db
def test_tableau_de_bord_cadre_compte_les_vrais_eleves(
    client_enseignant_cadre, user_enseignant_cadre, departement, cours, user_apprenant, user_apprenant_premium
):
    Departement.objects.filter(pk=departement.pk).update(cadre=user_enseignant_cadre.profile, est_actif=True)
    # Élève du même cursus mais d'un autre département : ne compte pas ici.
    autre = Departement.objects.create(nom="Autre", parcours=departement.parcours)
    _eleve("ailleurs", departement=autre)

    data = client_enseignant_cadre.get(reverse("enseignant-cadre-dashboard")).data
    assert data["stats"]["nb_apprenants"] == 2
    assert data["stats"]["nb_inscrits"] == 1
    dept = data["departements"][0]
    assert (dept["nb_apprenants"], dept["nb_inscrits"]) == (2, 1)
    assert dept["cours"][0]["nb_apprenants"] == 2


@pytest.mark.django_db
def test_niveaux_series_et_niveaux_vagues_desactives():
    from apps.formation.models import Niveau
    from apps.formation.services import niveaux_reference
    from apps.ia.services import _guide_niveau

    noms = niveaux_reference()
    for nom in ("Seconde C", "Première ABI", "Terminale AC", "Sixième"):
        assert nom in noms
    assert "Terminale" not in noms and "1ère" not in noms
    assert noms.index("Seconde A") < noms.index("Première A1") < noms.index("Terminale A1")
    assert noms.index("Terminale AC") < noms.index("Form 1")
    assert Niveau.objects.filter(nom__startswith="Terminale ", section="francophone_general").count() == 11
    assert not Niveau.objects.filter(nom__contains="(Tle ").exists()
    assert _guide_niveau("Terminale C") == _guide_niveau("Terminale")
