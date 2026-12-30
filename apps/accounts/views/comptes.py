"""
Comptes liés d'un apprenant (un compte par niveau) — voir
apps/accounts/comptes_lies.py.

- GET  /api/auth/comptes/            comptes du groupe de l'utilisateur
- POST /api/auth/comptes/changer/    {compte_id} → token du compte choisi
- POST /api/auth/changer-niveau/     crée le compte du nouveau niveau
"""

from django.contrib.auth.models import User
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.comptes_lies import (
    comptes_du_groupe,
    groupe_de,
    meme_groupe,
    propager_informations,
    resume_compte,
)
from apps.accounts.models import Profile
from apps.formation.models import Departement, Parcours


class ComptesLiesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Mes comptes liés",
        description="Comptes partageant l'e-mail / le téléphone de l'utilisateur (un par niveau).",
        tags=["accounts"],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        comptes = [
            resume_compte(u, actuel=request.user, request=request)
            for u in comptes_du_groupe(request.user)
            if u.is_active
        ]
        return Response({"comptes": comptes})


class ChangerCompteView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Passer sur un autre de mes comptes liés",
        description="Renvoie le token du compte choisi (même groupe) ; le client remplace sa session.",
        tags=["accounts"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        try:
            compte_id = int(request.data.get("compte_id"))
        except (TypeError, ValueError):
            return Response({"detail": "compte_id est obligatoire."}, status=400)
        cible = User.objects.filter(pk=compte_id, is_active=True).select_related("profile").first()
        if cible is None or not meme_groupe(request.user, cible):
            return Response({"detail": "Compte introuvable."}, status=404)
        profil = getattr(cible, "profile", None)
        if profil is None or not profil.is_active:
            return Response({"detail": "Ce compte n'est pas actif."}, status=403)
        token, _ = Token.objects.get_or_create(user=cible)
        return Response(
            {
                "token": token.key,
                "role": profil.user_type,
                "user": {"id": cible.id, "username": cible.username, "email": cible.email},
            }
        )


class ChangerNiveauSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    parcours = serializers.PrimaryKeyRelatedField(
        queryset=Parcours.objects.filter(type_parcours="cursus")
    )
    departement = serializers.PrimaryKeyRelatedField(
        queryset=Departement.objects.filter(est_actif=True)
    )
    niveau = serializers.CharField(max_length=100)
    name = serializers.CharField(required=False, allow_blank=True, max_length=300)
    date_naissance = serializers.DateField(required=False, allow_null=True)
    ville = serializers.CharField(required=False, allow_blank=True, max_length=100)
    ecole = serializers.CharField(required=False, allow_blank=True, max_length=150)

    def validate_username(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le nom d'utilisateur est obligatoire.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Ce nom d'utilisateur est déjà pris.")
        return value

    def validate(self, data):
        user = self.context["user"]
        departement = data["departement"]
        parcours = data["parcours"]
        niveau = data["niveau"].strip()
        if departement.parcours_id != parcours.id:
            raise serializers.ValidationError(
                {"departement": "Ce département n'appartient pas au parcours sélectionné."}
            )
        if not departement.est_accessible_par_niveau(niveau.lower()):
            raise serializers.ValidationError(
                {"niveau": "Ce niveau n'est pas proposé dans ce département."}
            )
        niveaux_existants = {
            (getattr(u, "profile", None) and (u.profile.niveau or "").strip().lower()) or ""
            for u in comptes_du_groupe(user)
        }
        if niveau.lower() == (user.profile.niveau or "").strip().lower():
            raise serializers.ValidationError(
                {"niveau": "Le nouveau niveau doit être différent du niveau actuel."}
            )
        if niveau.lower() in niveaux_existants:
            raise serializers.ValidationError(
                {"niveau": "Vous avez déjà un compte à ce niveau : changez de compte."}
            )
        data["niveau"] = niveau
        return data


class ChangerNiveauView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Changer de niveau (création d'un compte lié)",
        description=(
            "Crée un nouveau compte apprenant au niveau demandé, avec le même "
            "e-mail, téléphone et mot de passe. L'ancien compte est conservé "
            "intact et reste accessible (choix du compte à la connexion)."
        ),
        tags=["accounts"],
        request=ChangerNiveauSerializer,
        responses={201: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        ancien = request.user
        ancien_profil = getattr(ancien, "profile", None)
        if ancien_profil is None or ancien_profil.user_type != "apprenant":
            return Response({"detail": "Réservé aux apprenants."}, status=403)
        serializer = ChangerNiveauSerializer(data=request.data, context={"user": ancien})
        serializer.is_valid(raise_exception=True)
        donnees = serializer.validated_data

        with transaction.atomic():
            groupe = groupe_de(ancien)
            # Informations de base modifiables pendant la création : appliquées
            # à l'ancien compte puis propagées à tout le groupe.
            if "name" in donnees and donnees["name"].strip():
                first, *rest = donnees["name"].strip().split(" ", 1)
                ancien.first_name = first
                ancien.last_name = rest[0] if rest else ""
                ancien.save(update_fields=["first_name", "last_name"])
            champs_profil = []
            for champ in ("date_naissance", "ville"):
                if champ in donnees:
                    setattr(ancien_profil, champ, donnees[champ] or None)
                    champs_profil.append(champ)
            if champs_profil:
                ancien_profil.save(update_fields=champs_profil)

            nouveau = User.objects.create(
                username=donnees["username"],
                email=ancien.email,
                first_name=ancien.first_name,
                last_name=ancien.last_name,
                password=ancien.password,  # hash recopié : même mot de passe
            )
            Profile.objects.create(
                user=nouveau,
                user_type="apprenant",
                is_active=True,
                groupe_comptes=groupe,
                cursus=donnees["parcours"].nom,
                departement=donnees["departement"],
                niveau=donnees["niveau"],
                ecole=donnees.get("ecole") or "",
                phone=ancien_profil.phone,
                date_naissance=ancien_profil.date_naissance,
                ville=ancien_profil.ville,
                avatar=ancien_profil.avatar.name if ancien_profil.avatar else "",
            )
            propager_informations(ancien)

        return Response(
            {
                "detail": "Votre compte de niveau « %s » est créé. Connectez-vous pour l'utiliser."
                % donnees["niveau"],
                "compte": resume_compte(nouveau),
            },
            status=status.HTTP_201_CREATED,
        )


# Rôles qui peuvent ajouter un profil enseignant lié : tous les enseignants
# (secondaire, principal, cadre, coordonnateur) et l'administrateur général.
ROLES_ENSEIGNANTS = ("enseignant", "enseignant_principal", "enseignant_cadre", "enseignant_admin", "admin")


class AjouterProfilEnseignantView(APIView):
    """POST /api/auth/comptes/ajouter-profil-enseignant/  {username}

    Un enseignant qui a besoin d'un second profil (par exemple cadre d'un
    département et enseignant principal ailleurs) crée un compte lié : même
    e-mail, téléphone et mot de passe, nouveau nom d'utilisateur. Le nouveau
    profil est en attente de validation, comme toute inscription enseignant ;
    l'administration lui attribue ensuite son rôle. On passe d'un profil à
    l'autre sans ressaisir le mot de passe (« Mes comptes »)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Ajouter un profil enseignant (compte lié)",
        description=(
            "Ouvert aux enseignants, principaux, cadres et coordonnateurs : crée un compte "
            "lié de type enseignant secondaire (« enseignant »), en attente de validation."
        ),
        tags=["accounts"],
        request=OpenApiTypes.OBJECT,
        responses={201: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        ancien = request.user
        ancien_profil = getattr(ancien, "profile", None)
        if ancien_profil is None or ancien_profil.user_type not in ROLES_ENSEIGNANTS:
            return Response({"detail": "Réservé aux enseignants et à l'administration."}, status=403)
        username = " ".join(str(request.data.get("username") or "").split())
        if not username:
            return Response({"detail": "Le nom d'utilisateur est obligatoire."}, status=400)
        if " " in username or len(username) > 150:
            return Response({"detail": "Nom d'utilisateur invalide (sans espace)."}, status=400)
        if User.objects.filter(username__iexact=username).exists():
            return Response({"detail": "Ce nom d'utilisateur est déjà pris."}, status=400)
        en_attente = [
            u
            for u in comptes_du_groupe(ancien)
            if getattr(u, "profile", None) and not u.profile.is_active
        ]
        if en_attente:
            return Response(
                {"detail": "Un profil est déjà en attente de validation : patientez avant d'en créer un autre."},
                status=400,
            )

        with transaction.atomic():
            groupe = groupe_de(ancien)
            nouveau = User.objects.create(
                username=username,
                email=ancien.email,
                first_name=ancien.first_name,
                last_name=ancien.last_name,
                password=ancien.password,  # hash recopié : même mot de passe
            )
            Profile.objects.create(
                user=nouveau,
                user_type="enseignant",
                is_active=False,
                groupe_comptes=groupe,
                phone=ancien_profil.phone,
                date_naissance=ancien_profil.date_naissance,
                ville=ancien_profil.ville,
                bio=ancien_profil.bio,
                avatar=ancien_profil.avatar.name if ancien_profil.avatar else "",
            )

        return Response(
            {
                "detail": (
                    "Votre nouveau profil d'enseignant secondaire est créé et attend la validation "
                    "de l'administration. "
                    "Vous pourrez ensuite y passer depuis « Mes comptes »."
                ),
                "compte": resume_compte(nouveau),
            },
            status=status.HTTP_201_CREATED,
        )
