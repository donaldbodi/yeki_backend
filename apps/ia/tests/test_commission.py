"""
Tests P2.4 : commission Yéki IA en pourcentage (remplace l'ancien montant
fixe de 5 FCFA) — apps/ia/services.py.
"""

import pytest

from apps.core.models import ParametreSysteme
from apps.ia.services import calculate_cost, commission_yeki_sur_cout


@pytest.mark.django_db
def test_calculate_cost_applique_le_pourcentage_configure():
    ParametreSysteme.objects.filter(cle="commission_ia_pourcent").update(valeur="20")
    ParametreSysteme.objects.filter(cle="usd_to_xaf").update(valeur="600")
    ParametreSysteme.objects.filter(cle="solde_min_ia").update(valeur="1")

    # 1000 tokens input, 500 output — coût de base connu, pas au plancher
    cout = calculate_cost(100_000, 100_000)
    # Modèle par défaut Claude Sonnet 5.5 (2 $ / 10 $ par million) :
    # base_usd = 0.1*2 + 0.1*10 = 1.2 ; base_xaf = 720 ; total = 864
    assert cout == 864


@pytest.mark.django_db
def test_commission_change_si_le_parametre_change():
    """
    Utilise `.save()` (pas `.filter().update()`, qui contourne post_save et
    donc l'invalidation du cache — comportement Django standard, pas un
    bug) pour vérifier que le paramètre est bien relu à chaque appel.
    """
    ParametreSysteme.objects.filter(cle="usd_to_xaf").update(valeur="600")
    ParametreSysteme.objects.filter(cle="solde_min_ia").update(valeur="1")

    param = ParametreSysteme.objects.get(cle="commission_ia_pourcent")
    param.valeur = "20"
    param.save()
    cout_20 = calculate_cost(100_000, 100_000)

    param.valeur = "50"
    param.save()
    cout_50 = calculate_cost(100_000, 100_000)

    assert cout_50 > cout_20


@pytest.mark.django_db
def test_commission_yeki_sur_cout_derive_la_bonne_part():
    ParametreSysteme.objects.filter(cle="commission_ia_pourcent").update(valeur="20")
    # cout_total = base * 1.20 -> commission = cout_total * 20/120
    cout_total = 120
    commission = commission_yeki_sur_cout(cout_total)
    assert commission == 20  # base=100, commission=20, total=120


@pytest.mark.django_db
def test_cout_plafonne_au_plancher_prix_ia_pas_au_solde_minimum():
    """
    Bug corrigé (business plan §4.5.2, déjà signalé par le CDC) :
    `calculate_cost()` plafonnait au SOLDE MINIMUM (`solde_min_ia`, un
    seuil d'ACCÈS distinct — voir `verifier_solde_suffisant`), produisant
    une marge implicite non annoncée sur les courtes requêtes. Le
    plancher de PRIX est désormais `plancher_prix_ia` (5 FCFA) —
    `solde_min_ia` à 20 ne doit pas influencer le prix.
    """
    ParametreSysteme.objects.filter(cle="solde_min_ia").update(valeur="20")
    # Très peu de tokens -> coût de base quasi nul, doit être plafonné au
    # plancher de PRIX (5 FCFA), PAS au solde minimum (20).
    cout = calculate_cost(1, 1)
    assert cout == 5


@pytest.mark.django_db
def test_seuils_ia_appliques_par_la_migration():
    from apps.ia.services import modele_ia, plancher_prix_ia, solde_min_ia

    assert modele_ia() == "claude-sonnet-5-5"
    assert plancher_prix_ia() == 5
    assert solde_min_ia() == 10


@pytest.mark.django_db
def test_cout_facture_au_tarif_du_modele_qui_a_repondu():
    ParametreSysteme.objects.filter(cle="usd_to_xaf").update(valeur="600")
    ParametreSysteme.objects.filter(cle="commission_ia_pourcent").update(valeur="20")
    # Relais Opus 4.8 (5 $ / 25 $) : plus cher que Sonnet 5.5 (2 $ / 10 $).
    assert calculate_cost(100_000, 100_000, "claude-opus-4-8") > calculate_cost(100_000, 100_000)
