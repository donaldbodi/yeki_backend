"""
Cours visibles selon le niveau de l'apprenant, type de formation unique,
certificats des formations certifiantes.
"""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.formation import certificats
from apps.formation.models import CertificatFormation, Cours, Lecon, Module, Parcours, ProgressionLecon
from apps.formation.services import cours_pour_apprenant


@pytest.fixture
def formation_classique(db):
    parcours = Parcours.objects.create(nom="Formations", type_parcours="formation")
    from apps.formation.models import Departement

    return Departement.objects.create(nom="Licence Info", parcours=parcours, est_formation_classique=True)


def _image_png(largeur=1200, hauteur=850):
    tampon = io.BytesIO()
    Image.new("RGB", (largeur, hauteur), "white").save(tampon, "PNG")
    return SimpleUploadedFile("modele.png", tampon.getvalue(), content_type="image/png")


@pytest.mark.django_db
def test_formation_classique_seulement_le_niveau_de_l_apprenant(formation_classique, user_apprenant):
    du_niveau = Cours.objects.create(titre="Algo", niveau="Terminale", departement=formation_classique)
    Cours.objects.create(titre="Réseaux", niveau="Licence 1", departement=formation_classique)
    assert list(cours_pour_apprenant(formation_classique, user_apprenant.profile)) == [du_niveau]


@pytest.mark.django_db
def test_prepa_sans_cours_du_niveau_ne_montre_rien(db, user_apprenant):
    from apps.formation.models import Departement

    prepa = Departement.objects.create(
        nom="ENS", parcours=Parcours.objects.create(nom="Prépas", type_parcours="prepa"), est_prepa_concours=True
    )
    Cours.objects.create(titre="Maths", niveau="Licence 3", departement=prepa)
    assert list(cours_pour_apprenant(prepa, user_apprenant.profile)) == []


@pytest.mark.django_db
def test_formation_metier_tous_les_cours(db, user_apprenant):
    from apps.formation.models import Departement

    metier = Departement.objects.create(
        nom="Couture", parcours=Parcours.objects.create(nom="F", type_parcours="formation"), est_formation_metier=True
    )
    Cours.objects.create(titre="Bases", niveau="debutant", departement=metier)
    assert cours_pour_apprenant(metier, user_apprenant.profile).count() == 1


@pytest.mark.django_db
def test_cours_d_un_autre_niveau_refuse(client_apprenant, departement):
    autre = Cours.objects.create(titre="Autre", niveau="Seconde C", departement=departement)
    reponse = client_apprenant.get(reverse("cours-modules", args=[autre.pk]))
    assert reponse.status_code == 403
    assert client_apprenant.get(f"/api/cours/{autre.pk}/exercices/").status_code == 403


@pytest.mark.django_db
def test_cours_du_niveau_accessible(client_apprenant, cours):
    assert client_apprenant.get(reverse("cours-modules", args=[cours.pk])).status_code == 200


@pytest.mark.django_db
def test_formation_ne_peut_pas_etre_metier_et_classique(client_enseignant_admin, user_enseignant_admin):
    parcours = Parcours.objects.create(nom="F", type_parcours="formation", admin=user_enseignant_admin.profile)
    reponse = client_enseignant_admin.post(
        reverse("departements-creer"),
        {
            "nom": "Mixte",
            "periode": 3,
            "parcours_id": parcours.pk,
            "est_formation_metier": True,
            "est_formation_classique": True,
        },
        format="json",
    )
    assert reponse.status_code == 400
    assert "un seul type" in reponse.data["detail"]


@pytest.mark.django_db
def test_certificat_cycle_complet(client_enseignant_admin, user_enseignant_admin, client_apprenant, user_apprenant, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    parcours = Parcours.objects.create(nom="F", type_parcours="formation", admin=user_enseignant_admin.profile)
    from apps.formation.models import Departement

    dept = Departement.objects.create(
        nom="Couture", parcours=parcours, est_formation_metier=True, est_certifiante=True
    )
    cours = Cours.objects.create(titre="Bases", niveau="debutant", departement=dept)
    module = Module.objects.create(cours=cours, titre="M1", ordre=1)
    lecon = Lecon.objects.create(cours=cours, module=module, titre="L1")

    # L'enseignant dépose le modèle et règle les positions.
    reponse = client_enseignant_admin.post(
        reverse("departement-modele-certificat", args=[dept.pk]),
        {"modele": _image_png(), "position_nom": "0.5", "position_details": "0.7"},
        format="multipart",
    )
    assert reponse.status_code == 200, reponse.data
    dept.refresh_from_db()
    assert dept.certificat_position_nom == 0.5
    apercu = client_enseignant_admin.get(reverse("departement-apercu-certificat", args=[dept.pk]))
    assert apercu.status_code == 200 and apercu["Content-Type"] == "image/png"

    # Formation pas terminée : pas de certificat.
    url = reverse("mon-certificat", args=[dept.pk])
    etat = client_apprenant.get(url).data
    assert etat["disponible"] and not etat["eligible"] and etat["lecons_total"] == 1
    assert client_apprenant.post(url).status_code == 409

    # Toutes les leçons terminées : certificat généré une seule fois.
    ProgressionLecon.objects.create(apprenant=user_apprenant, lecon=lecon, cours=cours, terminee=True, pourcentage=100)
    premier = client_apprenant.post(url)
    assert premier.status_code == 200
    assert premier.data["certificat"]["numero"].startswith("YK-")
    assert client_apprenant.post(url).data["certificat"]["numero"] == premier.data["certificat"]["numero"]
    certificat = CertificatFormation.objects.get()
    with certificat.fichier.open("rb") as f:
        assert f.read(4) == b"%PDF"


@pytest.mark.django_db
def test_modele_certificat_refuse_un_fichier_non_image(client_enseignant_admin, user_enseignant_admin):
    parcours = Parcours.objects.create(nom="F", type_parcours="formation", admin=user_enseignant_admin.profile)
    from apps.formation.models import Departement

    dept = Departement.objects.create(nom="X", parcours=parcours, est_formation_metier=True, est_certifiante=True)
    faux = SimpleUploadedFile("modele.png", b"pas une image", content_type="image/png")
    reponse = client_enseignant_admin.post(
        reverse("departement-modele-certificat", args=[dept.pk]), {"modele": faux}, format="multipart"
    )
    assert reponse.status_code == 400


def test_verifier_modele_trop_petit():
    with pytest.raises(ValueError):
        certificats.verifier_modele(_image_png(300, 200))
