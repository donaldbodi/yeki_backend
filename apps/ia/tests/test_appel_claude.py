"""
Appel à l'API Claude (SDK officiel) : extraction du texte (les blocs de
réflexion éventuels sont ignorés), refus de sécurité, historique, repli
serveur sur Claude Sonnet 5.5 et facturation au modèle qui a répondu.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from apps.ia import services


def _reponse(blocs, stop_reason="end_turn", model="claude-sonnet-5-5"):
    return SimpleNamespace(
        content=blocs,
        stop_reason=stop_reason,
        stop_details=None,
        model=model,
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
    client_factice.beta.messages.create.return_value = _reponse(
        [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text="Bonjour !")]
    )
    resultat = services.call_claude_api("système", "Salut", [])
    assert resultat == ("Bonjour !", 120, 40, None, "claude-sonnet-5-5")
    kwargs = client_factice.beta.messages.create.call_args.kwargs
    assert kwargs["model"] == "claude-sonnet-5-5"
    assert kwargs["betas"] == [services.BETA_REPLI]
    assert kwargs["fallbacks"] == "default"
    assert "temperature" not in kwargs and "thinking" not in kwargs
    client_factice.messages.create.assert_not_called()


@pytest.mark.django_db
def test_haiku_sans_repli_serveur(client_factice):
    client_factice.messages.create.return_value = _reponse(
        [SimpleNamespace(type="text", text="ok")], model="claude-haiku-5-5"
    )
    with patch.object(services, "modele_ia", return_value="claude-haiku-5-5"):
        services.call_claude_api("système", "Salut", [])
    kwargs = client_factice.messages.create.call_args.kwargs
    assert "fallbacks" not in kwargs and "betas" not in kwargs
    client_factice.beta.messages.create.assert_not_called()


@pytest.mark.django_db
def test_repli_renvoie_le_modele_qui_a_repondu(client_factice):
    client_factice.beta.messages.create.return_value = _reponse(
        [
            SimpleNamespace(type="fallback"),
            SimpleNamespace(type="text", text="Explication"),
        ],
        model="claude-opus-4-8",
    )
    texte, _, _, erreur, modele = services.call_claude_api("système", "Question de SVT", [])
    assert (texte, erreur, modele) == ("Explication", None, "claude-opus-4-8")


@pytest.mark.django_db
def test_refus_ne_renvoie_pas_de_texte(client_factice):
    client_factice.beta.messages.create.return_value = _reponse([], stop_reason="refusal")
    texte, _, _, erreur, _ = services.call_claude_api("système", "question", [])
    assert texte is None and erreur


@pytest.mark.django_db
def test_historique_commence_par_l_apprenant(client_factice):
    client_factice.beta.messages.create.return_value = _reponse([SimpleNamespace(type="text", text="ok")])
    historique = [
        {"role": "assistant", "content": "Yeki IA : ancienne réponse"},
        {"role": "user", "content": "Q1"},
        {"role": "assistant", "content": "R1"},
    ]
    services.call_claude_api("système", "Q2", historique)
    messages = client_factice.beta.messages.create.call_args.kwargs["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[-1]["content"] == "Q2"


def test_modele_inconnu_facture_au_tarif_le_plus_eleve():
    assert services.tarif_modele("modele-inconnu") == max(services.TARIFS_MODELES_USD.values())
    assert services.tarif_modele("claude-haiku-5-5") == (0.10, 0.50)


def test_prefixe_le_plus_long_gagne():
    assert services.tarif_modele("claude-sonnet-5-5") == (2.00, 10.00)
    assert services.tarif_modele("claude-opus-5-5") == (4.00, 20.00)
    assert services.tarif_modele("claude-opus-5") == (5.00, 25.00)
