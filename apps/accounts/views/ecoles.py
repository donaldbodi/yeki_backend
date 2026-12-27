"""Recherche d'école pour le champ « École » des apprenants (table Ecole)."""

from django.db.models import Case, IntegerField, Value, When
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import Ecole, normaliser_recherche

MOTS_SUPERIEUR = ("licence", "master", "bts", "hnd", "doctorat", "l1", "l2", "l3", "m1", "m2")
LIMITE = 30


def categorie_du_niveau(niveau):
    """« superieur » pour un niveau du supérieur (table Niveau), sinon « secondaire »."""
    from apps.formation.models import Niveau

    niveau = (niveau or "").strip()
    if not niveau:
        return ""
    section = Niveau.objects.filter(nom__iexact=niveau).values_list("section", flat=True).first()
    if section:
        return "superieur" if section == "superieur" else "secondaire"
    mots = normaliser_recherche(niveau).split()
    return "superieur" if any(m.startswith(MOTS_SUPERIEUR) for m in mots) else "secondaire"


@extend_schema(
    tags=["Profil"],
    summary="Rechercher une école du Cameroun",
    description=(
        "Écoles secondaires ou supérieures (noms réels, © contributeurs OpenStreetMap). "
        "`categorie` filtre ; sans elle, `niveau` (ou celui du profil) la déduit."
    ),
    parameters=[
        OpenApiParameter("q", str, description="Texte recherché (nom, ville, département, région)"),
        OpenApiParameter("categorie", str, enum=["secondaire", "superieur"]),
        OpenApiParameter("niveau", str, description="Niveau choisi, pour déduire la catégorie"),
    ],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def rechercher_ecoles(request):
    profil = getattr(request.user, "profile", None)
    categorie = request.query_params.get("categorie", "").strip()
    if categorie not in ("secondaire", "superieur"):
        categorie = categorie_du_niveau(request.query_params.get("niveau") or getattr(profil, "niveau", ""))

    ecoles = Ecole.objects.filter(actif=True)
    if categorie:
        ecoles = ecoles.filter(categorie=categorie)

    texte = normaliser_recherche(request.query_params.get("q", ""))[:80]
    for mot in texte.split()[:6]:
        ecoles = ecoles.filter(recherche__contains=mot)

    nom_debut = texte.split()[0] if texte else ""
    ville = normaliser_recherche(getattr(profil, "ville", "") or "")
    ordre = []
    if nom_debut:
        # Le nom commence par le texte tapé : en tête.
        ecoles = ecoles.annotate(
            _debut=Case(When(recherche__startswith=texte, then=Value(0)), default=Value(1), output_field=IntegerField())
        )
        ordre.append("_debut")
    if ville:
        # Écoles de la ville de l'apprenant ensuite.
        ecoles = ecoles.annotate(
            _ville=Case(When(recherche__contains=ville, then=Value(0)), default=Value(1), output_field=IntegerField())
        )
        ordre.append("_ville")
    ecoles = ecoles.order_by(*ordre, "nom")[:LIMITE]

    return Response(
        {
            "categorie": categorie,
            "resultats": [
                {
                    "id": e.id,
                    "nom": e.nom,
                    "categorie": e.categorie,
                    "statut": e.statut,
                    "ville": e.ville,
                    "region": e.region,
                }
                for e in ecoles
            ],
            "source": "© contributeurs OpenStreetMap",
        }
    )
