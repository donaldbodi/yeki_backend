"""
Appel à l'API Claude (SDK officiel) : extraction du texte (les blocs de
réflexion éventuels sont ignorés), refus de sécurité, historique.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from apps.ia import services


def _reponse(blocs, stop_reason="end_turn"):
    return SimpleNamespace(
        content=blocs,
        stop_reason=stop_reason,
        stop_details=None,
        usage=SimpleNamespace(input_tokens=120, output_tokens=40),
    )


@pytest.fixture
def client_factice():
    client = MagicMock()
    with patch.object(services, "ANTHROPIC_API_KEY", "test"), patch.object(
        services, "_client_claude", return_value=client
    ):
        yield client


@pytest.mark.django_db
def test_texte_extrait_et_reflexion_ignoree(client_factice):
    client_factice.messages.create.return_value = _reponse(
        [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text="Bonjour !")]
    )
    texte, entree, sortie, erreur = services.call_claude_api("système", "Salut", [])
    assert (texte, entree, sortie, erreur) == ("Bonjour !", 120, 40, None)
    kwargs = client_factice.messages.create.call_args.kwargs
    assert kwargs["model"] == "claude-haiku-5-5"
    assert "temperature" not in kwargs


@pytest.mark.django_db
def test_refus_ne_renvoie_pas_de_texte(client_factice):
    client_factice.messages.create.return_value = _reponse([], stop_reason="refusal")
    texte, _, _, erreur = services.call_claude_api("système", "question", [])
    assert texte is None and erreur


@pytest.mark.django_db
def test_historique_commence_par_l_apprenant(client_factice):
    client_factice.messages.create.return_value = _reponse([SimpleNamespace(type="text", text="ok")])
    historique = [
        {"role": "assistant", "content": "Yeki IA : ancienne réponse"},
        {"role": "user", "content": "Q1"},
        {"role": "assistant", "content": "R1"},
    ]
    services.call_claude_api("système", "Q2", historique)
    messages = client_factice.messages.create.call_args.kwargs["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[-1]["content"] == "Q2"


def test_modele_inconnu_facture_au_tarif_le_plus_eleve():
    assert services.tarif_modele("modele-inconnu") == max(services.TARIFS_MODELES_USD.values())
    assert services.tarif_modele("claude-haiku-5-5") == (0.10, 0.50)
