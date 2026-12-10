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
        with transaction.atomic():
            AbonnementPremium.objects.filter(utilisateur=request.user, departement=departement).delete()
            DemandeAccesFormation.objects.filter(apprenant=request.user, departement=departement).delete()
            departement.apprenants_autorises.remove(request.user)
            suivi.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
