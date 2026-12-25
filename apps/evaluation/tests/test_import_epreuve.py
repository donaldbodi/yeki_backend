"""
Import d'une épreuve photographiée (lecture simulée de Claude), photo du
développement d'une réponse directe et copie corrigée.
"""

import io
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.evaluation.import_epreuve import texte_vers_html
from apps.evaluation.models import Devoir, Exercice, QuestionDevoir, ReponseDevoir, SoumissionDevoir


@pytest.fixture(autouse=True)
def _medias(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    }


def _photo(nom="page.jpg", taille=(800, 1000)):
    tampon = io.BytesIO()
    Image.new("RGB", taille, "white").save(tampon, format="JPEG")
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type="image/jpeg")


LECTURE = {
    "type_document": "epreuve",
    "titre": "Devoir de physique",
    "enonces": [
        {
            "texte": "Un mobile de masse $m = 2\\,kg$ glisse.\n\n[[FIGURE 1]]",
            "questions": [
                {"texte": "1) Calculer son poids.", "choix": [], "points": 2},
                {"texte": "2) Le mouvement est :", "choix": ["uniforme", "accéléré"], "points": 1},
            ],
        },
        {"texte": "Exercice 2", "questions": [{"texte": "a. Définir la vitesse.", "choix": [], "points": 0}]},
    ],
    "figures": [{"numero": 1, "photo": 1, "x0": 100, "y0": 100, "x1": 600, "y1": 500, "legende": "Plan incliné"}],
}


def _claude(donnees=LECTURE, stop="end_turn"):
    reponse = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps(donnees))],
        stop_reason=stop,
        usage=SimpleNamespace(input_tokens=3000, output_tokens=800),
        model="claude-sonnet-5-5",
    )
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: reponse))
    client.with_options = lambda **kw: client
    return client


@pytest.mark.django_db
def test_analyse_des_photos_donne_un_brouillon_structure(client_enseignant_principal):
    with patch("apps.evaluation.import_epreuve.ANTHROPIC_API_KEY", "cle"), patch(
        "apps.evaluation.import_epreuve._client_claude", return_value=_claude()
    ):
        r = client_enseignant_principal.post(
            reverse("epreuve-analyser-photos"), {"photos": [_photo()]}, format="multipart"
        )
    assert r.status_code == 200, r.data
    assert r.data["type_document"] == "epreuve"
    assert len(r.data["enonces"]) == 2
    premier = r.data["enonces"][0]
    assert 'class="yk-formula"' in premier["contenu_html"]
    assert 'class="yk-image"' in premier["contenu_html"] and "Plan incliné" in premier["contenu_html"]
    assert premier["questions"][1]["choix"] == ["uniforme", "accéléré"]
    assert r.data["nb_figures"] == 1


@pytest.mark.django_db
def test_analyse_reservee_aux_enseignants(client_apprenant):
    r = client_apprenant.post(reverse("epreuve-analyser-photos"), {"photos": [_photo()]}, format="multipart")
    assert r.status_code == 403


def test_texte_vers_html_echappe_et_convertit():
    sortie = texte_vers_html("Si <a> alors $x^2$", {}, {})
    assert "&lt;a&gt;" in sortie and 'data-latex="x^2"' in sortie


@pytest.mark.django_db
def test_import_devoir_reponses_directes(client_enseignant_principal, user_enseignant_principal, cours):
    cours.enseignant_principal = user_enseignant_principal.profile
    cours.save(update_fields=["enseignant_principal"])
    devoir = Devoir.objects.create(titre="D", enonce="", cours_lie=cours, date_limite="2030-01-01T00:00:00Z")
    corps = {
        "type_correction": "manuel",
        "enonces": [
            {"contenu": "<p>Énoncé 1</p>", "questions": [
                {"enonce": "Q1", "type_question": "texte", "points": 2, "reponse_attendue": "P = 20 N"},
                {"enonce": "Q2", "type_question": "texte", "points": 1, "reponse_attendue": "accéléré"},
            ]},
            {"contenu": "<p>Énoncé 2</p>", "questions": [
                {"enonce": "Q3", "type_question": "texte", "points": 1, "reponse_attendue": "v = d/t"},
            ]},
        ],
    }
    r = client_enseignant_principal.post(reverse("devoir-importer", args=[devoir.id]), corps, format="json")
    assert r.status_code == 201, r.data
    devoir.refresh_from_db()
    assert devoir.type_correction == "manuel"
    assert devoir.questions.count() == 3
    assert list(devoir.enonces.order_by("ordre").values_list("contenu", flat=True))[-2:] == [
        "<p>Énoncé 1</p>",
        "<p>Énoncé 2</p>",
    ]


@pytest.mark.django_db
def test_import_devoir_tout_ou_rien(client_enseignant_principal, user_enseignant_principal, cours):
    cours.enseignant_principal = user_enseignant_principal.profile
    cours.save(update_fields=["enseignant_principal"])
    devoir = Devoir.objects.create(titre="D", enonce="", cours_lie=cours, date_limite="2030-01-01T00:00:00Z")
    corps = {"type_correction": "auto", "enonces": [{"contenu": "x", "questions": [
        {"enonce": "Q1", "type_question": "qcm", "choix": [{"texte": "a", "est_correct": True}, {"texte": "b"}]},
        {"enonce": "Q2", "type_question": "qcm", "choix": [{"texte": "seul", "est_correct": True}]},
    ]}]}
    r = client_enseignant_principal.post(reverse("devoir-importer", args=[devoir.id]), corps, format="json")
    assert r.status_code == 400
    assert devoir.questions.count() == 0


@pytest.mark.django_db
def test_import_exercice(client_enseignant_principal, user_enseignant_principal, exercice):
    exercice.cours.enseignant_principal = user_enseignant_principal.profile
    exercice.cours.save(update_fields=["enseignant_principal"])
    corps = {"enonce": "<p>Données</p>", "questions": [
        {"text": "Q1", "type_question": "qcm", "points": 1, "bonne_reponse": "a",
         "choix": [{"texte": "a", "est_correct": True}, {"texte": "b", "est_correct": False}]},
        {"text": "Q2", "type_question": "texte", "points": 1, "bonne_reponse": "42"},
    ]}
    r = client_enseignant_principal.post(reverse("exercice-importer", args=[exercice.id]), corps, format="json")
    assert r.status_code == 201, r.data
    exercice.refresh_from_db()
    assert exercice.enonce == "<p>Données</p>" and exercice.questions.count() >= 2


@pytest.mark.django_db
def test_photo_de_reponse_puis_copie_corrigee(
    client_apprenant_premium, user_apprenant_premium, client_enseignant_principal, user_enseignant_principal, devoir
):
    devoir.cours_lie.enseignant_principal = user_enseignant_principal.profile
    devoir.cours_lie.save(update_fields=["enseignant_principal"])
    question = QuestionDevoir.objects.create(devoir=devoir, enonce="Q", type_question="texte", points=2)
    soum = SoumissionDevoir.objects.create(utilisateur=user_apprenant_premium, devoir=devoir, statut="en_cours")

    url = reverse("devoir-reponse-photo", args=[devoir.id, question.id])
    r = client_apprenant_premium.post(url, {"photo": _photo("dev.jpg")}, format="multipart")
    assert r.status_code == 200, r.data
    assert ReponseDevoir.objects.get(soumission=soum, question=question).photo

    detail = client_enseignant_principal.get(reverse("soumission-detail", args=[soum.id])).data
    assert detail["reponses"][0]["photo_url"]

    copie = SimpleUploadedFile("copie.pdf", b"%PDF-1.4 test", content_type="application/pdf")
    r = client_enseignant_principal.post(
        reverse("soumission-copie-corrigee", args=[soum.id]), {"fichier": copie}, format="multipart"
    )
    assert r.status_code == 200, r.data
    soum.refresh_from_db()
    assert soum.copie_corrigee

    # Un élève ne dépose pas de copie corrigée.
    r = client_apprenant_premium.post(
        reverse("soumission-copie-corrigee", args=[soum.id]),
        {"fichier": SimpleUploadedFile("x.pdf", b"%PDF", content_type="application/pdf")},
        format="multipart",
    )
    assert r.status_code == 403
