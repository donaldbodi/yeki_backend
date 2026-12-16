"""Vocapic : images commentées à la voix, sur une question ou une réponse."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.forum.models import QuestionForum, ReponseQuestion, SequenceVocapic

URL = "/api/forum/questions/"


@pytest.fixture(autouse=True)
def _medias_temporaires(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def _image(nom="photo.jpg"):
    tampon = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(tampon, "JPEG")
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type="image/jpeg")


def _audio(nom="voix.m4a"):
    return SimpleUploadedFile(nom, b"audio", content_type="audio/mp4")


def _sequences(n):
    donnees = {}
    for i in range(n):
        donnees[f"vocapic_image_{i}"] = _image()
        donnees[f"vocapic_audio_{i}"] = _audio()
        donnees[f"vocapic_duree_{i}"] = str((i + 1) * 1000)
    return donnees


@pytest.mark.django_db
def test_question_avec_plusieurs_sequences_dans_l_ordre(client_apprenant_premium):
    reponse = client_apprenant_premium.post(
        URL, {"contenu": "", "source": "libre", **_sequences(3)}, format="multipart"
    )
    assert reponse.status_code == 201, reponse.data
    assert [s["duree_ms"] for s in reponse.data["vocapic"]] == [1000, 2000, 3000]
    assert reponse.data["vocapic"][0]["audio_url"].endswith(".m4a")

    liste = client_apprenant_premium.get(URL).data["results"]
    assert len(liste[0]["vocapic"]) == 3
    detail = client_apprenant_premium.get(f"{URL}{reponse.data['id']}/").data
    assert len(detail["vocapic"]) == 3


@pytest.mark.django_db
def test_reponse_vocapic_sans_texte(client_apprenant_premium, user_apprenant_premium):
    question = QuestionForum.objects.create(auteur=user_apprenant_premium, contenu="?", source="libre")
    url = f"{URL}{question.id}/repondre/"
    reponse = client_apprenant_premium.post(url, _sequences(1), format="multipart")
    assert reponse.status_code == 201, reponse.data
    assert len(reponse.data["vocapic"]) == 1
    detail = client_apprenant_premium.get(f"{URL}{question.id}/").data
    assert len(detail["reponses"][0]["vocapic"]) == 1
    # Rien du tout : toujours refusé.
    assert client_apprenant_premium.post(url, {"contenu": " "}, format="json").status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize(
    "donnees",
    [
        {"vocapic_image_0": _image()},
        {"vocapic_audio_0": _audio()},
        {"vocapic_image_0": _image(), "vocapic_audio_0": _audio("page.html")},
        {
            "vocapic_image_0": SimpleUploadedFile("x.jpg", b"pas une image"),
            "vocapic_audio_0": _audio(),
        },
    ],
    ids=["sans_audio", "sans_image", "extension_interdite", "image_invalide"],
)
def test_sequence_invalide_refusee_sans_rien_creer(
    client_apprenant_premium, user_apprenant_premium, donnees
):
    question = QuestionForum.objects.create(auteur=user_apprenant_premium, contenu="?", source="libre")
    reponse = client_apprenant_premium.post(
        f"{URL}{question.id}/repondre/", {"contenu": "Voici", **donnees}, format="multipart"
    )
    assert reponse.status_code == 400
    assert ReponseQuestion.objects.count() == 0 and SequenceVocapic.objects.count() == 0


@pytest.mark.django_db
def test_nombre_de_sequences_limite(client_apprenant_premium):
    reponse = client_apprenant_premium.post(
        URL, {"contenu": "Trop", "source": "libre", **_sequences(11)}, format="multipart"
    )
    assert reponse.status_code == 400
    assert QuestionForum.objects.count() == 0
