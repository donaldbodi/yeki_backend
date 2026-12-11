"""
« Mes formations » et « Mes prépas concours » de l'apprenant.

Deux listes distinctes (jamais mélangées) : `type=formation` ou
`type=prepa`, d'après le type du parcours du département.

- GET    /api/apprenant/mes-departements/?type=formation|prepa
- POST   /api/apprenant/mes-departements/            {departement_id}
- PATCH  /api/apprenant/mes-departements/<id>/       {masque: bool}
- DELETE /api/apprenant/mes-departements/<id>/

Masquer cache le département de la liste sans rien perdre. Retirer le
supprime de la liste ET fait perdre à l'apprenant tout ce qui le lie à ce
département : abonnements, accès accordé, demandes d'accès (demande
produit : « perdre tout, y compris les abonnements »). Les paiements passés
restent dans l'historique.
"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.services import _get_profile
from apps.formation.models import DemandeAccesFormation, Departement, DepartementSuivi
from apps.formation.views.parcours import serialiser_departement_apprenant

TYPES = ("formation", "prepa")


def _apprenant_ou_erreur(request):
    profile = _get_profile(request.user)
    if not profile or profile.user_type != "apprenant":
        return None, Response({"detail": "Accès réservé aux apprenants."}, status=status.HTTP_403_FORBIDDEN)
    return profile, None


class MesDepartementsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Mes formations / Mes prépas concours",
        description=(
            "Départements ajoutés par l'apprenant à sa liste, du type demandé "
            "(`formation` ou `prepa`), masqués compris (champ `masque`)."
        ),
        tags=["formation"],
        parameters=[OpenApiParameter("type", OpenApiTypes.STR, OpenApiParameter.QUERY, required=True)],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        profile, erreur = _apprenant_ou_erreur(request)
        if erreur:
            return erreur
        type_parcours = request.query_params.get("type", "")
        if type_parcours not in TYPES:
            return Response({"detail": "type doit valoir « formation » ou « prepa »."}, status=400)
        suivis = DepartementSuivi.objects.filter(
            apprenant=request.user, departement__parcours__type_parcours=type_parcours
        ).select_related("departement__parcours", "departement__cadre__user")
        resultats = []
        for suivi in suivis:
            donnees = serialiser_departement_apprenant(suivi.departement, profile, request)
            donnees["suivi"] = True
            donnees["masque"] = suivi.masque
            resultats.append(donnees)
        return Response(resultats)

    @extend_schema(
        summary="Ajouter une formation / une prépa concours à ma liste",
        tags=["formation"],
        request=OpenApiTypes.OBJECT,
        responses={201: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        profile, erreur = _apprenant_ou_erreur(request)
        if erreur:
            return erreur
        departement = get_object_or_404(
            Departement,
            pk=request.data.get("departement_id"),
            est_actif=True,
            parcours__type_parcours__in=TYPES,
        )
        # Même règle que le catalogue : seulement ce qui correspond au profil.
        if not departement.est_accessible_par_niveau((profile.niveau or "").strip().lower()):
            return Response(
                {"detail": "Ce département ne correspond pas à votre niveau."},
                status=status.HTTP_403_FORBIDDEN,
            )
        suivi, cree = DepartementSuivi.objects.get_or_create(apprenant=request.user, departement=departement)
        if not cree and suivi.masque:
            # Ajouté de nouveau depuis le catalogue : il réapparaît.
            suivi.masque = False
            suivi.save(update_fields=["masque"])
        return Response(
            {"departement_id": departement.id, "masque": suivi.masque},
            status=status.HTTP_201_CREATED if cree else status.HTTP_200_OK,
        )


class MonDepartementView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Masquer ou afficher un département de ma liste",
        tags=["formation"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
    )
    def patch(self, request, departement_id):
        _profile, erreur = _apprenant_ou_erreur(request)
        if erreur:
            return erreur
        suivi = get_object_or_404(DepartementSuivi, apprenant=request.user, departement_id=departement_id)
        masque = request.data.get("masque")
        if not isinstance(masque, bool):
            return Response({"detail": "masque doit valoir true ou false."}, status=400)
        suivi.masque = masque
        suivi.save(update_fields=["masque"])
        return Response({"departement_id": departement_id, "masque": suivi.masque})

    @extend_schema(
        summary="Retirer un département de ma liste (perte des abonnements)",
        description=(
            "Supprime le département de la liste et fait perdre à l'apprenant "
            "abonnements, accès accordé et demandes d'accès à ce département."
        ),
        tags=["formation"],
        responses={204: None},
    )
    def delete(self, request, departement_id):
        _profile, erreur = _apprenant_ou_erreur(request)
        if erreur:
            return erreur
        from apps.paiement.models import AbonnementPremium

        suivi = get_object_or_404(DepartementSuivi, apprenant=request.user, departement_id=departement_id)
        departement = suivi.departement
        if _profile.departement_id == departement.id:
            return Response(
                {"detail": "C'est votre département actif : utilisez-en un autre avant de le retirer."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            AbonnementPremium.objects.filter(utilisateur=request.user, departement=departement).delete()
            DemandeAccesFormation.objects.filter(apprenant=request.user, departement=departement).delete()
            departement.apprenants_autorises.remove(request.user)
            suivi.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ── Départements du cursus (secondaire, université…) ─────────────────────
#
# Un apprenant de cursus peut suivre plusieurs départements du MÊME parcours
# (ex. Générale et Technique) et passer de l'un à l'autre : un seul est
# « actif » à la fois (`Profile.departement`, dont dépendent les cours
# affichés). Changer de département actif ne touche ni au niveau ni à rien
# d'autre ; chaque département garde ses propres forfaits et abonnements.


def _parcours_cursus(profile):
    from apps.formation.models import Parcours

    if not profile.cursus:
        return None
    return Parcours.objects.filter(nom=profile.cursus, type_parcours="cursus").first()


def _suivre_departement_actif(user, profile, parcours):
    """Département actif de l'apprenant dans ce parcours (ou None). Celui
    choisi à l'inscription fait toujours partie de ses départements suivis."""
    if not profile.departement_id or profile.departement.parcours_id != parcours.id:
        return None
    DepartementSuivi.objects.get_or_create(apprenant=user, departement=profile.departement)
    return profile.departement


def _serialiser_dept_cursus(dept, profile, user, request, actif=False):
    from apps.core.services import AccesService
    from apps.formation.models import Cours

    image_url = None
    if dept.image:
        image_url = request.build_absolute_uri(dept.image.url)
    return {
        "id": dept.id,
        "nom": dept.nom,
        "description": dept.description or "",
        "couleur": dept.couleur,
        "image_url": image_url,
        "nb_cours": Cours.objects.filter(departement=dept, niveau=profile.niveau or "").count(),
        "actif": actif,
        "premium": AccesService.est_premium(user, dept),
    }


class MonCursusView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Départements de mon cursus",
        description=(
            "Départements suivis du parcours cursus de l'apprenant (`suivis`, "
            "dont l'actif), et ceux qu'il peut encore ajouter (`disponibles`)."
        ),
        tags=["formation"],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        profile, erreur = _apprenant_ou_erreur(request)
        if erreur:
            return erreur
        parcours = _parcours_cursus(profile)
        if parcours is None:
            return Response({"parcours": None, "niveau": profile.niveau or "", "suivis": [], "disponibles": []})
        actif = _suivre_departement_actif(request.user, profile, parcours)
        suivis_ids = set(
            DepartementSuivi.objects.filter(
                apprenant=request.user, departement__parcours=parcours
            ).values_list("departement_id", flat=True)
        )
        depts = Departement.objects.filter(parcours=parcours, est_actif=True).order_by("nom")
        suivis, disponibles = [], []
        for dept in depts:
            if dept.id in suivis_ids:
                suivis.append(
                    _serialiser_dept_cursus(
                        dept, profile, request.user, request, actif=actif is not None and dept.id == actif.id
                    )
                )
            elif dept.est_accessible_par_niveau((profile.niveau or "").strip().lower()):
                disponibles.append(_serialiser_dept_cursus(dept, profile, request.user, request))
        return Response(
            {
                "parcours": {"id": parcours.id, "nom": parcours.nom},
                "niveau": profile.niveau or "",
                "suivis": suivis,
                "disponibles": disponibles,
            }
        )

    @extend_schema(
        summary="Ajouter un département à mon cursus",
        tags=["formation"],
        request=OpenApiTypes.OBJECT,
        responses={201: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        profile, erreur = _apprenant_ou_erreur(request)
        if erreur:
            return erreur
        parcours = _parcours_cursus(profile)
        if parcours is None:
            return Response({"detail": "Aucun cursus associé à votre compte."}, status=400)
        departement = get_object_or_404(
            Departement, pk=request.data.get("departement_id"), est_actif=True, parcours=parcours
        )
        if not departement.est_accessible_par_niveau((profile.niveau or "").strip().lower()):
            return Response(
                {"detail": "Ce département ne correspond pas à votre niveau."},
                status=status.HTTP_403_FORBIDDEN,
            )
        _suivre_departement_actif(request.user, profile, parcours)
        _suivi, cree = DepartementSuivi.objects.get_or_create(apprenant=request.user, departement=departement)
        return Response(
            {"departement_id": departement.id},
            status=status.HTTP_201_CREATED if cree else status.HTTP_200_OK,
        )


class ActiverDepartementCursusView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Utiliser un autre département de mon cursus",
        description=(
            "Change le département actif (cours affichés). Le niveau, les "
            "abonnements et la progression ne sont pas modifiés. Le client "
            "demande ensuite une reconnexion."
        ),
        tags=["formation"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        profile, erreur = _apprenant_ou_erreur(request)
        if erreur:
            return erreur
        parcours = _parcours_cursus(profile)
        if parcours is None:
            return Response({"detail": "Aucun cursus associé à votre compte."}, status=400)
        departement = get_object_or_404(
            Departement, pk=request.data.get("departement_id"), est_actif=True, parcours=parcours
        )
        _suivre_departement_actif(request.user, profile, parcours)
        if not DepartementSuivi.objects.filter(apprenant=request.user, departement=departement).exists():
            return Response({"detail": "Ajoutez d'abord ce département à votre cursus."}, status=400)
        profile.departement = departement
        profile.save(update_fields=["departement"])
        return Response({"departement_id": departement.id, "nom": departement.nom})
