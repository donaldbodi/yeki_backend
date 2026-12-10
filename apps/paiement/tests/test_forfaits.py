"""
Forfaits en ligne mois / cycle / année (voir `apps/formation/cycles.py`) :
- cycle : contenus 365 jours, forum et devoirs jusqu'à la fin du cycle payé ;
- année : tout pendant 365 jours, même entre deux cycles ;
- un cycle de 12 mois est une année.
"""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.core.services import AccesService
from apps.evaluation.models import Devoir
from apps.forum.models import QuestionForum
from apps.notifications.models import Notification
from apps.paiement.models import AbonnementPremium
from apps.paiement.services import activer_abonnement, finaliser_paiement


@pytest.fixture
def dept_trois_cycles(departement):
    """3 cycles de 3 mois répartis sur l'année ; on est dans le 1er."""
    departement.cycle_date_debut = timezone.localdate() - timedelta(days=10)
    departement.cycle_duree_mois = 3
    departement.cycle_nombre = 3
    departement.cycle_placement = "repartis"
    departement.prix_mensuel = 1000
    departement.prix_cycle = 2500
    departement.prix_annuel = 8000
    departement.save()
    return departement


def _payer(user, dept, type_abonnement, montant=2500):
    finaliser_paiement(
        user_apprenant=user,
        categorie="abonnement",
        montant=montant,
        moyen="manuel",
        departement=dept,
        type_abonnement=type_abonnement,
    )
    return AbonnementPremium.objects.get(utilisateur=user, departement=dept)


@pytest.mark.django_db
def test_forfait_cycle_contenus_un_an_forum_et_devoirs_jusqu_a_la_fin_du_cycle(dept_trois_cycles, user_apprenant):
    abo = _payer(user_apprenant, dept_trois_cycles, "cycle")
    assert abo.type_abonnement == "cycle"
    assert abo.fin - timezone.now() > timedelta(days=364)
    assert abo.fin_cycle == dept_trois_cycles.cycle_en_cours().fin_dt

    assert AccesService.est_premium(user_apprenant, dept_trois_cycles)
    assert AccesService.forum_accessible(user_apprenant, dept_trois_cycles)
    assert AccesService.peut_soumettre(user_apprenant, Devoir, departement=dept_trois_cycles)

    # Le cycle payé est terminé : contenus oui, forum et devoirs non.
    abo.fin_cycle = timezone.now() - timedelta(days=1)
    abo.save()
    assert AccesService.est_premium(user_apprenant, dept_trois_cycles)
    assert not AccesService.forum_accessible(user_apprenant, dept_trois_cycles)
    assert not AccesService.peut_voir(user_apprenant, QuestionForum, departement=dept_trois_cycles)
    assert not AccesService.peut_voir(user_apprenant, Devoir, departement=dept_trois_cycles)
    assert not AccesService.peut_soumettre(user_apprenant, Devoir, departement=dept_trois_cycles)

    # Nouveau paiement : tout est rouvert.
    abo = _payer(user_apprenant, dept_trois_cycles, "cycle")
    assert AccesService.peut_soumettre(user_apprenant, Devoir, departement=dept_trois_cycles)


@pytest.mark.django_db
def test_forfait_annee_forum_ouvert_entre_deux_cycles(departement, user_apprenant):
    # Un seul cycle de 3 mois, terminé il y a ~5 mois : entre deux cycles.
    departement.cycle_date_debut = timezone.localdate() - timedelta(days=240)
    departement.cycle_duree_mois = 3
    departement.cycle_nombre = 1
    departement.save()
    _payer(user_apprenant, departement, "annuel", montant=8000)
    assert AccesService.forum_accessible(user_apprenant, departement)
    assert AccesService.peut_soumettre(user_apprenant, Devoir, departement=departement)


@pytest.mark.django_db
def test_cycle_de_douze_mois_est_une_annee(departement, user_apprenant):
    departement.cycle_date_debut = timezone.localdate()
    departement.cycle_duree_mois = 12
    departement.cycle_nombre = 1
    departement.save()
    abo = _payer(user_apprenant, departement, "cycle")
    assert abo.type_abonnement == "annuel"
    assert abo.fin_cycle is None


@pytest.mark.django_db
def test_un_forfait_plus_court_ne_retire_pas_l_annee_en_cours(dept_trois_cycles, user_apprenant):
    annee = _payer(user_apprenant, dept_trois_cycles, "annuel", montant=8000)
    fin_annee = annee.fin
    abo = activer_abonnement(user_apprenant, dept_trois_cycles, "mensuel")
    assert abo.type_abonnement == "annuel"
    assert abo.fin >= fin_annee


@pytest.mark.django_db
def test_statut_par_departement_avec_les_trois_forfaits(client_apprenant, dept_trois_cycles):
    dept_trois_cycles.prix_presentiel_mensuel = 500
    dept_trois_cycles.prix_presentiel_cycle = 1200
    dept_trois_cycles.prix_presentiel_annuel = 4000
    dept_trois_cycles.save()
    reponse = client_apprenant.get(f"/api/abonnement/statut/?departement_id={dept_trois_cycles.id}")
    assert reponse.status_code == 200
    data = reponse.data
    assert (data["prix_mensuel"], data["prix_cycle"], data["prix_annuel"]) == (1000, 2500, 8000)
    assert (data["prix_presentiel_mensuel"], data["prix_presentiel_cycle"], data["prix_presentiel_annuel"]) == (
        500,
        1200,
        4000,
    )
    assert data["cycle_est_annee"] is False
    assert data["libelle_abonnement_cycle"] == "Forfait cycle (3 mois)"


@pytest.mark.django_db
def test_statut_cycle_d_un_an_sans_forfait_cycle(client_apprenant, departement):
    departement.cycle_date_debut = timezone.localdate()
    departement.cycle_duree_mois = 12
    departement.cycle_nombre = 1
    departement.prix_cycle = 5000
    departement.prix_annuel = 5000
    departement.save()
    data = client_apprenant.get(f"/api/abonnement/statut/?departement_id={departement.id}").data
    assert data["cycle_est_annee"] is True
    assert data["prix_cycle"] == 0
    assert data["prix_annuel"] == 5000


@pytest.mark.django_db
def test_forfait_presentiel_seul_ne_debloque_rien(dept_trois_cycles, user_apprenant):
    finaliser_paiement(
        user_apprenant=user_apprenant,
        categorie="presentiel",
        montant=1200,
        moyen="manuel",
        departement=dept_trois_cycles,
        type_abonnement="cycle",
    )
    assert not AccesService.est_premium(user_apprenant, dept_trois_cycles)


@pytest.mark.django_db
def test_cycle_termine_ne_recoit_plus_les_devoirs(dept_trois_cycles, user_apprenant, cours):
    profil = user_apprenant.profile
    profil.cursus = dept_trois_cycles.parcours.nom
    profil.save(update_fields=["cursus"])
    abo = _payer(user_apprenant, dept_trois_cycles, "cycle")
    abo.fin_cycle = timezone.now() - timedelta(days=1)
    abo.save()

    devoir = Devoir.objects.create(
        titre="Devoir cycle",
        enonce="Énoncé.",
        date_limite=timezone.now() + timedelta(days=7),
        cours_lie=cours,
        est_publie=False,
    )
    devoir.est_publie = True
    devoir.save(update_fields=["est_publie"])
    assert not Notification.objects.filter(utilisateur=user_apprenant, type="devoir", objet_id=devoir.id).exists()
