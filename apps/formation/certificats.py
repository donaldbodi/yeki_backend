"""
Certificats des formations certifiantes.

L'enseignant administrateur dépose une image modèle (PNG/JPG) du certificat,
avec deux zones laissées vides : le nom de l'apprenant et une ligne de
détails. Quand l'apprenant a terminé toutes les leçons des cours de la
formation (ceux de son niveau, voir `cours_pour_apprenant`), il obtient son
certificat : le nom, la formation, la date et un numéro unique sont écrits
sur le modèle, le tout enregistré une fois en PDF puis téléchargeable.
"""

import io
import os

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import formats, timezone
from PIL import Image, ImageColor, ImageDraw, ImageFont

from apps.formation.models import CertificatFormation, Lecon, ProgressionLecon
from apps.formation.services import cours_pour_apprenant

FORMATS_MODELE = ("PNG", "JPEG")
TAILLE_MAX_MODELE = 8 * 1024 * 1024
LARGEUR_MIN_MODELE = 800

_DOSSIER_POLICES = "/usr/share/fonts/truetype/dejavu"


class CertificatIndisponible(Exception):
    pass


def _police(nom_fichier, taille):
    try:
        return ImageFont.truetype(os.path.join(_DOSSIER_POLICES, nom_fichier), taille)
    except OSError:
        # Poste de développement sans DejaVu : police intégrée à Pillow.
        return ImageFont.load_default(size=taille)


def verifier_modele(fichier) -> None:
    """Lève ValueError (message affichable) si l'image modèle ne convient pas."""
    if fichier.size > TAILLE_MAX_MODELE:
        raise ValueError("Le modèle ne doit pas dépasser 8 Mo.")
    try:
        image = Image.open(fichier)
        image.verify()
    except Exception as exc:
        raise ValueError("Le modèle doit être une image PNG ou JPG.") from exc
    finally:
        fichier.seek(0)
    if image.format not in FORMATS_MODELE:
        raise ValueError("Le modèle doit être une image PNG ou JPG.")
    if image.width < LARGEUR_MIN_MODELE:
        raise ValueError(f"Image trop petite : au moins {LARGEUR_MIN_MODELE} pixels de large.")


def progression(user, dept) -> tuple[int, int]:
    """(leçons terminées, leçons au total) dans les cours de la formation."""
    profile = getattr(user, "profile", None)
    cours_ids = list(cours_pour_apprenant(dept, profile).values_list("id", flat=True))
    total = Lecon.objects.filter(cours_id__in=cours_ids).count()
    faites = ProgressionLecon.objects.filter(
        apprenant=user, cours_id__in=cours_ids, terminee=True, lecon__cours_id__in=cours_ids
    ).values("lecon_id").distinct().count()
    return min(faites, total), total


def disponible(dept) -> bool:
    return bool(dept.est_certifiante and dept.modele_certificat)


def nom_apprenant(user) -> str:
    return f"{user.first_name} {user.last_name}".strip() or user.username


def _texte_centre(dessin, largeur, y, texte, police_fichier, taille, couleur, largeur_max):
    police = _police(police_fichier, taille)
    # Réduit la taille tant que le texte déborde de la zone utile.
    while taille > 12 and dessin.textlength(texte, font=police) > largeur_max:
        taille = int(taille * 0.92)
        police = _police(police_fichier, taille)
    dessin.text((largeur / 2, y), texte, font=police, fill=couleur, anchor="mm")


def rendre(dept, nom, numero, date) -> Image.Image:
    """Image du certificat (aussi utilisée pour l'aperçu de l'enseignant)."""
    with dept.modele_certificat.open("rb") as f:
        image = Image.open(f)
        image.load()
    image = image.convert("RGB")
    largeur, hauteur = image.size
    dessin = ImageDraw.Draw(image)
    try:
        couleur = ImageColor.getrgb(dept.certificat_couleur_texte or "#1F2937")
    except ValueError:
        couleur = (31, 41, 55)
    utile = largeur * 0.8
    _texte_centre(
        dessin, largeur, hauteur * dept.certificat_position_nom, nom,
        "DejaVuSerif-Bold.ttf", int(largeur * 0.055), couleur, utile,
    )
    details = f"Formation « {dept.nom} » · délivré le {formats.date_format(date, 'j F Y')} · N° {numero}"
    _texte_centre(
        dessin, largeur, hauteur * dept.certificat_position_details, details,
        "DejaVuSans.ttf", int(largeur * 0.021), couleur, utile,
    )
    return image


def _pdf(image) -> bytes:
    tampon = io.BytesIO()
    # Résolution choisie pour une page proche du format A4.
    resolution = max(image.width, image.height) / 11.69
    image.save(tampon, "PDF", resolution=resolution)
    return tampon.getvalue()


def apercu_png(dept) -> bytes:
    image = rendre(dept, "Prénom et Nom de l'apprenant", "YK-0000-000000", timezone.localdate())
    image.thumbnail((1400, 1400))
    tampon = io.BytesIO()
    image.save(tampon, "PNG", optimize=True)
    return tampon.getvalue()


def obtenir(user, dept) -> CertificatFormation:
    """Certificat de l'apprenant, généré au premier appel s'il y a droit."""
    existant = CertificatFormation.objects.filter(apprenant=user, departement=dept).first()
    if existant:
        return existant
    if not disponible(dept):
        raise CertificatIndisponible("Cette formation ne délivre pas encore de certificat.")
    faites, total = progression(user, dept)
    if total == 0 or faites < total:
        raise CertificatIndisponible(
            f"Terminez toutes les leçons de la formation pour obtenir votre certificat ({faites}/{total})."
        )
    nom = nom_apprenant(user)
    maintenant = timezone.now()
    try:
        with transaction.atomic():
            certificat = CertificatFormation.objects.create(
                apprenant=user, departement=dept, nom_affiche=nom,
                numero=f"tmp-{user.pk}-{dept.pk}",
            )
            certificat.numero = f"YK-{maintenant.year}-{certificat.pk:06d}"
            contenu = _pdf(rendre(dept, nom, certificat.numero, timezone.localdate()))
            certificat.fichier.save(f"certificat-{certificat.numero}.pdf", ContentFile(contenu), save=False)
            certificat.save(update_fields=["numero", "fichier"])
            return certificat
    except IntegrityError:
        # Deux demandes simultanées : l'autre a créé le certificat.
        return CertificatFormation.objects.get(apprenant=user, departement=dept)
