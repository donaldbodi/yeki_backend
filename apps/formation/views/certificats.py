"""
Certificats des formations certifiantes (voir apps/formation/certificats.py).

- Enseignant administrateur du parcours : dépôt / retrait du modèle, réglage
  de la position du nom et des détails, aperçu.
- Apprenant : état de son certificat (progression) et génération au premier
  téléchargement, une fois toutes les leçons terminées.
"""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.formation import certificats
from apps.formation.models import CertificatFormation, Departement


def _profil(user):
    return getattr(user, "profile", None)


def _est_admin_du_parcours(user, dept) -> bool:
    profil = _profil(user)
    if profil is None:
        return False
    if profil.user_type == "admin" or user.is_superuser:
        return True
    return profil.user_type == "enseignant_admin" and dept.parcours.admin_id == profil.pk


def _url(request, champ):
    return request.build_absolute_uri(champ.url) if champ else None


def infos_modele(request, dept) -> dict:
    """Champs du modèle de certificat, pour le formulaire de l'enseignant."""
    return {
        "modele_certificat_url": _url(request, dept.modele_certificat),
        "certificat_position_nom": dept.certificat_position_nom,
        "certificat_position_details": dept.certificat_position_details,
        "certificat_couleur_texte": dept.certificat_couleur_texte,
    }


def _position(valeur, defaut):
    try:
        return min(0.97, max(0.03, float(valeur)))
    except (TypeError, ValueError):
        return defaut


@extend_schema(tags=["formation"], summary="Modèle du certificat d'une formation certifiante")
class ModeleCertificatView(APIView):
    """
    POST   /api/departements/<pk>/modele-certificat/  (multipart : `modele`
           facultatif, `position_nom`, `position_details`, `couleur`)
    DELETE /api/departements/<pk>/modele-certificat/
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, pk):
        dept = get_object_or_404(Departement, pk=pk)
        if not _est_admin_du_parcours(request.user, dept):
            return Response({"detail": "Réservé à l'administrateur du parcours."}, status=403)
        modele = request.FILES.get("modele")
        if modele is not None:
            try:
                certificats.verifier_modele(modele)
            except ValueError as exc:
                return Response({"detail": str(exc)}, status=400)
            if dept.modele_certificat:
                dept.modele_certificat.delete(save=False)
            dept.modele_certificat = modele
        elif not dept.modele_certificat:
            return Response({"detail": "Choisissez l'image modèle du certificat."}, status=400)
        dept.certificat_position_nom = _position(
            request.data.get("position_nom"), dept.certificat_position_nom
        )
        dept.certificat_position_details = _position(
            request.data.get("position_details"), dept.certificat_position_details
        )
        couleur = str(request.data.get("couleur") or "").strip()
        if len(couleur) == 7 and couleur.startswith("#"):
            dept.certificat_couleur_texte = couleur
        dept.save(
            update_fields=[
                "modele_certificat",
                "certificat_position_nom",
                "certificat_position_details",
                "certificat_couleur_texte",
            ]
        )
        return Response(infos_modele(request, dept))

    def delete(self, request, pk):
        dept = get_object_or_404(Departement, pk=pk)
        if not _est_admin_du_parcours(request.user, dept):
            return Response({"detail": "Réservé à l'administrateur du parcours."}, status=403)
        if dept.modele_certificat:
            dept.modele_certificat.delete(save=False)
            dept.modele_certificat = None
            dept.save(update_fields=["modele_certificat"])
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["formation"], summary="Aperçu du certificat (image PNG)")
class ApercuCertificatView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        dept = get_object_or_404(Departement, pk=pk)
        if not _est_admin_du_parcours(request.user, dept):
            return Response({"detail": "Réservé à l'administrateur du parcours."}, status=403)
        if not dept.modele_certificat:
            return Response({"detail": "Aucun modèle de certificat."}, status=404)
        return HttpResponse(certificats.apercu_png(dept), content_type="image/png")


def _etat(request, dept, certificat=None) -> dict:
    faites, total = certificats.progression(request.user, dept)
    return {
        "certifiante": bool(dept.est_certifiante),
        "disponible": certificats.disponible(dept),
        "lecons_terminees": faites,
        "lecons_total": total,
        "eligible": total > 0 and faites >= total,
        "certificat": None
        if certificat is None
        else {
            "numero": certificat.numero,
            "nom": certificat.nom_affiche,
            "delivre_le": certificat.delivre_le.isoformat(),
            "url": _url(request, certificat.fichier),
        },
    }


@extend_schema(tags=["formation"], summary="Mon certificat de fin de formation")
class MonCertificatView(APIView):
    """
    GET  /api/formations/<pk>/certificat/ : progression et certificat éventuel.
    POST /api/formations/<pk>/certificat/ : génère le certificat (une fois).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        dept = get_object_or_404(Departement, pk=pk)
        certificat = CertificatFormation.objects.filter(apprenant=request.user, departement=dept).first()
        return Response(_etat(request, dept, certificat))

    def post(self, request, pk):
        dept = get_object_or_404(Departement, pk=pk)
        try:
            certificat = certificats.obtenir(request.user, dept)
        except certificats.CertificatIndisponible as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response(_etat(request, dept, certificat))
