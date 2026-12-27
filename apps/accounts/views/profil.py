from rest_framework.authtoken.models import Token
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.accounts.comptes_lies import email_pris, propager_informations, telephone_pris
from apps.accounts.models import Profile

from apps.accounts.serializers import ProfilDetailSerializer, normaliser_telephone
from apps.evaluation.models import Devoir
from apps.formation.statistiques import apprenants_et_inscrits
from apps.formation.models import Cours, Lecon, Departement
from apps.evaluation.models import SoumissionDevoir, EvaluationExercice

from drf_spectacular.utils import extend_schema, extend_schema_view
from drf_spectacular.types import OpenApiTypes
from apps.core.schema_examples import ERREURS_COURANTES, ERREURS_ECRITURE


@extend_schema_view(
    get=extend_schema(
        summary="Consulter son propre profil",
        description="Retourne le profil détaillé de l'utilisateur actuellement connecté.",
        tags=["accounts"],
        responses={200: ProfilDetailSerializer},
        examples=[*ERREURS_COURANTES],
    ),
)
class ProfilMeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        serializer = ProfilDetailSerializer(profile, context={"request": request})
        return Response(serializer.data, status=200)


@extend_schema_view(
    patch=extend_schema(
        summary="Mettre à jour son propre profil",
        description=(
            "Met à jour les champs modifiables du profil de l'utilisateur "
            "connecté : `first_name`, `last_name`, `email` (sur le compte "
            "utilisateur), ainsi que `phone`, `bio`, `sub_cursus`, `filiere`, "
            "`licence` et `avatar` (fichier image, sur le profil). Accepte "
            "multipart/form-data ou JSON. Tous les champs sont optionnels. "
            "`cursus`/`niveau` sont volontairement EXCLUS (lecture seule, "
            "demande explicite — aucun utilisateur ne doit pouvoir modifier "
            "ses informations de scolarité depuis son profil)."
        ),
        tags=["accounts"],
        request=OpenApiTypes.OBJECT,
        responses={200: ProfilDetailSerializer},
        examples=[*ERREURS_ECRITURE],
    ),
)
class ProfilUpdateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def patch(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        data = request.data

        # E-mail et téléphone servent aussi d'identifiants de connexion :
        # ils doivent rester propres à un seul compte (téléphone normalisé).
        # Seuls les comptes liés (même groupe) peuvent les partager.
        user = request.user
        if "phone" in data:
            numero = normaliser_telephone(data["phone"])
            if telephone_pris(numero, user):
                return Response({"detail": "Ce numéro de téléphone est déjà utilisé."}, status=400)
            profile.phone = numero
        if "email" in data and data["email"]:
            if email_pris(data["email"], user):
                return Response({"detail": "Cette adresse e-mail est déjà utilisée."}, status=400)

        # Champs User Django
        if "first_name" in data:
            user.first_name = data["first_name"]
        if "last_name" in data:
            user.last_name = data["last_name"]
        if "email" in data:
            user.email = data["email"]
        user.save()

        # Champs Profile — `cursus`/`niveau` volontairement EXCLUS
        # (lecture seule, demande explicite) : même en contournant le
        # formulaire Flutter (appel API direct), un utilisateur ne peut
        # plus modifier ses informations de scolarité.
        for field in ["date_naissance", "bio", "sub_cursus", "filiere", "licence"]:
            if field in data:
                setattr(profile, field, data[field])
        # École : champ réservé aux apprenants.
        if "ecole" in data and profile.user_type == "apprenant":
            profile.ecole = (data["ecole"] or "").strip()[:150]

        # Avatar (fichier image)
        if "avatar" in request.FILES:
            profile.avatar = request.FILES["avatar"]

        profile.save()
        # Nom, e-mail, téléphone, date de naissance, avatar : identiques sur
        # tous les comptes liés.
        propager_informations(user)

        serializer = ProfilDetailSerializer(profile, context={"request": request})
        return Response(serializer.data, status=200)


@extend_schema_view(
    delete=extend_schema(
        summary="Supprimer son propre compte",
        description=(
            "Supprime définitivement le compte de l'utilisateur connecté "
            "(utilisateur Django et profil associé) après suppression de son "
            "token d'authentification. Action irréversible."
        ),
        tags=["accounts"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class ProfilDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request):
        user = request.user
        try:
            user.auth_token.delete()
        except Token.DoesNotExist:
            pass
        user.delete()
        return Response({"detail": "Compte supprimé avec succès."}, status=200)


@extend_schema_view(
    get=extend_schema(
        summary="Statistiques personnelles selon le rôle",
        description=(
            "Retourne des statistiques adaptées au rôle du profil connecté : "
            "pour un apprenant — `nb_cours`, `nb_devoirs`, `moyenne` ; pour un "
            "enseignant principal ou secondaire — `nb_cours`, `nb_lecons`, "
            "`nb_devoirs` ; pour un enseignant cadre — `nb_departements`, "
            "`nb_cours`, `nb_devoirs` ; pour les autres rôles — valeurs par "
            "défaut à zéro."
        ),
        tags=["accounts"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class ProfilStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        role = profile.user_type
        stats = {}

        if role == "apprenant":
            stats = statistiques_apprenant(request.user, profile)

        elif role in ["enseignant_principal", "enseignant"]:
            if role == "enseignant_principal":
                cours_qs = Cours.objects.filter(enseignant_principal=profile)
            else:
                cours_qs = profile.cours_secondaires.all()
            nb_lecons = Lecon.objects.filter(created_by=profile).count()
            depts = set(cours_qs.values_list("departement_id", flat=True))
            nb_apprenants, nb_inscrits = apprenants_et_inscrits(depts)
            stats = {
                "nb_cours": cours_qs.count(),
                "nb_lecons": nb_lecons,
                "nb_devoirs": Devoir.objects.filter(cours_lie__in=cours_qs).count(),
                "nb_apprenants": nb_apprenants,
                "nb_inscrits": nb_inscrits,
            }

        elif role == "enseignant_cadre":
            depts = list(Departement.objects.filter(cadre=profile).values_list("pk", flat=True))
            nb_apprenants, nb_inscrits = apprenants_et_inscrits(depts)
            stats = {
                "nb_departements": len(depts),
                "nb_cours": Cours.objects.filter(departement__cadre=profile).count(),
                "nb_devoirs": Devoir.objects.filter(cours_lie__departement__cadre=profile).count(),
                "nb_apprenants": nb_apprenants,
                "nb_inscrits": nb_inscrits,
            }

        else:
            stats = {"nb_cours": 0, "nb_devoirs": 0, "moyenne": 0.0}

        return Response(stats, status=200)


def statistiques_apprenant(user, profile):
    """
    Statistiques du profil d'un apprenant, cohérentes avec le classement :
    - `nb_cours` : cours de son département (à défaut, de son parcours) ;
    - `nb_devoirs` : devoirs rendus (soumis, en retard ou corrigés) ;
    - `moyenne` (/20) : exercices et devoirs corrigés, pondérés comme au
      classement (poids de l'étoile d'un exercice, coefficient d'un devoir) ;
      `moyenne_exercices` et `moyenne_devoirs` (/20) en détail.
    """
    from apps.evaluation.services import ClassementService

    if profile.departement_id:
        nb_cours = Cours.objects.filter(departement_id=profile.departement_id).count()
    elif profile.cursus:
        nb_cours = Cours.objects.filter(departement__parcours__nom=profile.cursus).count()
    else:
        nb_cours = 0

    rendus = SoumissionDevoir.objects.filter(utilisateur=user, statut__in=["soumis", "en_retard", "corrige"])
    poids = ClassementService.poids_par_etoile()

    exercices = [
        (score / total * 20, poids.get(etoiles, 1.0))
        for score, total, etoiles in EvaluationExercice.objects.filter(user=user).values_list(
            "score", "total", "exercice__etoiles"
        )
        if total
    ]
    devoirs = [
        (note / note_sur * 20, coefficient or 1.0)
        for note, note_sur, coefficient in rendus.filter(statut="corrige", note__isnull=False).values_list(
            "note", "devoir__note_sur", "devoir__coefficient"
        )
        if note_sur
    ]

    def moyenne(notes):
        total_poids = sum(p for _, p in notes)
        return round(sum(n * p for n, p in notes) / total_poids, 1) if total_poids else 0.0

    return {
        "nb_cours": nb_cours,
        "nb_devoirs": rendus.count(),
        "nb_devoirs_corriges": len(devoirs),
        "nb_exercices": len(exercices),
        "moyenne": moyenne(exercices + devoirs),
        "moyenne_exercices": moyenne(exercices),
        "moyenne_devoirs": moyenne(devoirs),
    }
