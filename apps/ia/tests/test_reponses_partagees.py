"""
Réponses Yéki IA partagées : une question déjà posée dans les mêmes
conditions est servie sans nouvel appel à Claude, au prix plancher.
"""

from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.accounts.models import Profile
from apps.core.models import ParametreSysteme
from apps.formation.models import Lecon, Module
from apps.ia.models import ReponseIAPartagee
from apps.paiement.models import YekiWallet

QUESTION = "Explique-moi la dérivée d'une fonction composée"


@pytest.fixture(autouse=True)
def _parametres(db):
    for cle, valeur in {"plancher_prix_ia": "5", "solde_min_ia": "10", "commission_ia_pourcent": "20", "usd_to_xaf": "600"}.items():
        ParametreSysteme.objects.update_or_create(cle=cle, defaults={"valeur": valeur})


def _solde(user, solde=None):
    wallet = YekiWallet.get_or_create_wallet(user)
    if solde is not None:
        wallet.solde = solde
        wallet.save(update_fields=["solde"])
    return wallet.solde


def _poser(client, cours, message=QUESTION, reponse="Réponse de Claude.", tokens=(9000, 3000)):
    with patch("apps.ia.views.ANTHROPIC_API_KEY", "cle"), patch("apps.ia.views.call_claude_api") as claude:
        claude.return_value = (reponse, tokens[0], tokens[1], None, "claude-sonnet-5-5")
        retour = client.post(reverse("ia-chat", args=[cours.id]), {"message": message}, format="json")
    return retour, claude.call_count


@pytest.fixture
def deux_eleves(user_apprenant, user_apprenant_premium, client_apprenant, client_apprenant_premium):
    for u in (user_apprenant, user_apprenant_premium):
        Profile.objects.filter(user=u).update(niveau="Terminale")
        _solde(u, 1000)
    return (user_apprenant, client_apprenant), (user_apprenant_premium, client_apprenant_premium)


@pytest.mark.django_db
def test_meme_question_memes_conditions_servie_au_prix_plancher(deux_eleves, cours):
    (a, client_a), (b, client_b) = deux_eleves
    r1, appels1 = _poser(client_a, cours)
    assert r1.status_code == 200 and appels1 == 1 and r1.data["reponse_partagee"] is False
    assert r1.data["cout_xaf"] > 5

    # Même question, casse et ponctuation différentes : pas de nouvel appel.
    r2, appels2 = _poser(client_b, cours, message="  EXPLIQUE-moi la dérivée d'une fonction   composée ?")
    assert r2.status_code == 200 and appels2 == 0
    assert r2.data["reponse_partagee"] is True
    assert r2.data["reponse"] == r1.data["reponse"]
    assert r2.data["cout_xaf"] == 5
    assert _solde(b) == 995
    assert ReponseIAPartagee.objects.get().nb_reutilisations == 1


@pytest.mark.django_db
def test_niveau_different_nouvel_appel(deux_eleves, cours):
    (a, client_a), (b, client_b) = deux_eleves
    Profile.objects.filter(user=b).update(niveau="Licence 2")
    _poser(client_a, cours)
    r2, appels = _poser(client_b, cours)
    assert appels == 1 and r2.data["reponse_partagee"] is False


@pytest.mark.django_db
def test_document_du_cours_modifie_nouvel_appel(deux_eleves, cours):
    (a, client_a), (b, client_b) = deux_eleves
    _poser(client_a, cours)
    module = Module.objects.create(cours=cours, titre="Chapitre 1", ordre=1)
    lecon = Lecon.objects.create(module=module, cours=cours, titre="Dérivées", description="d", fichier_pdf="lecons/pdf/v1.pdf")
    _poser(client_b, cours)  # nouvel état du cours : B paie le prix normal et la réponse est gardée
    # Le PDF est remplacé, sous le même titre : la réponse gardée ne sert plus.
    Lecon.objects.filter(pk=lecon.pk).update(fichier_pdf="lecons/pdf/v2.pdf")
    r2, appels = _poser(client_b, cours)
    assert appels == 1 and r2.data["reponse_partagee"] is False


@pytest.mark.django_db
def test_question_courte_ou_avec_image_jamais_partagee(deux_eleves, cours):
    (a, client_a), (b, client_b) = deux_eleves
    _poser(client_a, cours, message="Et pourquoi ?")
    _, appels = _poser(client_b, cours, message="Et pourquoi ?")
    assert appels == 1
    assert not ReponseIAPartagee.objects.exists()


@pytest.mark.django_db
def test_reponse_apres_une_conversation_non_gardee(deux_eleves, cours):
    (a, client_a), (b, client_b) = deux_eleves
    _poser(client_a, cours, message="Bonjour, je commence le chapitre des dérivées")
    ReponseIAPartagee.objects.all().delete()
    _poser(client_a, cours)  # 2e message de A : appuyé sur la conversation
    assert not ReponseIAPartagee.objects.filter(question=QUESTION).exists()
