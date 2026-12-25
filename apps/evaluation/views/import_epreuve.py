"""
Import d'une épreuve photographiée : analyse des photos (brouillon), puis
enregistrement du brouillon relu par l'enseignant dans un devoir ou un
exercice. Voir apps/evaluation/import_epreuve.py.
"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ConflictError
from apps.core.schema_examples import ERREURS_ECRITURE
from apps.evaluation.import_epreuve import AnalyseImpossible, analyser_photos
from apps.evaluation.models import Devoir, EnonceDevoir, Exercice
from apps.evaluation.serializers import QuestionCreateSerializer, QuestionDevoirCreateUpdateSerializer
from apps.evaluation.views.devoirs import _profile_autorise_gerer_devoir

ROLES_ENSEIGNANTS = {"enseignant", "enseignant_principal", "enseignant_cadre", "enseignant_admin", "admin"}


def _profil(user):
    return getattr(user, "profile", None)


@extend_schema_view(
    post=extend_schema(
        summary="Lire une épreuve photographiée",
        description=(
            "Multipart, champ `photos` répété (1 à 6 photos, dans l'ordre des pages). "
            "Renvoie un brouillon : `{type_document, titre, enonces: [{contenu_html, "
            "questions: [{texte_html, choix, points}]}], nb_figures}`. Les schémas sont "
            "découpés, nettoyés et insérés dans le HTML. Rien n'est enregistré dans un "
            "devoir ou un exercice. Analyse offerte par Yéki."
        ),
        tags=["evaluation"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_ECRITURE],
    ),
)
class AnalyserEpreuvePhotosView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_scope = "ia"

    def post(self, request):
        profil = _profil(request.user)
        if profil is None or profil.user_type not in ROLES_ENSEIGNANTS:
            return Response({"detail": "Réservé aux enseignants."}, status=status.HTTP_403_FORBIDDEN)
        try:
            brouillon = analyser_photos(request.FILES.getlist("photos"), request)
        except AnalyseImpossible as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        return Response(brouillon)


class _QuestionDevoirImport(serializers.Serializer):
    enonce = serializers.CharField()
    type_question = serializers.ChoiceField(choices=["qcm", "texte"])
    points = serializers.FloatField(required=False, default=1)
    choix = serializers.ListField(child=serializers.DictField(), required=False, default=list)
    reponse_attendue = serializers.CharField(required=False, allow_blank=True, default="")


class _EnonceDevoirImport(serializers.Serializer):
    contenu = serializers.CharField(allow_blank=True)
    questions = _QuestionDevoirImport(many=True)


class _DevoirImport(serializers.Serializer):
    type_correction = serializers.ChoiceField(choices=["auto", "manuel"])
    enonces = _EnonceDevoirImport(many=True)


@extend_schema_view(
    post=extend_schema(
        summary="Enregistrer une épreuve importée dans un devoir",
        description=(
            "Corps : `{type_correction: \"auto\"|\"manuel\", enonces: [{contenu, questions: "
            "[{enonce, type_question, points, choix: [{texte, est_correct}], reponse_attendue}]}]}`. "
            "`auto` : QCM corrigés automatiquement ; `manuel` : réponses directes "
            "corrigées par l'enseignant (l'élève joint la photo de son développement). "
            "Tout ou rien : une question invalide n'enregistre rien. Devoir non publié."
        ),
        tags=["evaluation"],
        request=OpenApiTypes.OBJECT,
        responses={201: OpenApiTypes.OBJECT},
        examples=[*ERREURS_ECRITURE],
    ),
)
class ImporterEpreuveDevoirView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    @transaction.atomic
    def post(self, request, devoir_id):
        devoir = get_object_or_404(Devoir, pk=devoir_id)
        profil = _profil(request.user)
        if profil is None or not _profile_autorise_gerer_devoir(devoir, profil):
            return Response({"detail": "Seul l'enseignant du cours peut importer des questions."}, status=403)
        if devoir.est_publie:
            raise ConflictError("Ce devoir est déjà publié : aucune question ne peut plus être ajoutée.")

        donnees = _DevoirImport(data=request.data)
        donnees.is_valid(raise_exception=True)
        type_correction = donnees.validated_data["type_correction"]
        if devoir.type_correction != type_correction:
            devoir.type_correction = type_correction
            devoir.save(update_fields=["type_correction"])

        erreurs = {}
        ordre_question = devoir.questions.count()
        nb_questions = 0
        for i, e in enumerate(donnees.validated_data["enonces"]):
            # Le devoir naît avec un énoncé vide (ordre 1) : il est rempli en premier.
            enonce = devoir.enonces.filter(contenu="", questions__isnull=True).order_by("ordre").first()
            if enonce is not None:
                enonce.contenu = e["contenu"]
                enonce.save(update_fields=["contenu"])
            else:
                enonce = EnonceDevoir.objects.create(
                    devoir=devoir, contenu=e["contenu"], ordre=devoir.enonces.count() + 1
                )
            for j, q in enumerate(e["questions"]):
                ordre_question += 1
                question = QuestionDevoirCreateUpdateSerializer(
                    data={**q, "ordre": ordre_question}, context={"type_correction": type_correction}
                )
                if not question.is_valid():
                    erreurs[f"enonce {i + 1}, question {j + 1}"] = question.errors
                    continue
                question.save(devoir=devoir, enonce_devoir=enonce)
                nb_questions += 1
        if erreurs:
            transaction.set_rollback(True)
            return Response({"detail": "Certaines questions sont incomplètes.", "questions": erreurs}, status=400)
        return Response(
            {"devoir_id": devoir.id, "nb_enonces": devoir.enonces.count(), "nb_questions": nb_questions},
            status=status.HTTP_201_CREATED,
        )


class _ExerciceImport(serializers.Serializer):
    enonce = serializers.CharField(required=False, allow_blank=True)
    questions = serializers.ListField(child=serializers.DictField(), allow_empty=False)


@extend_schema_view(
    post=extend_schema(
        summary="Enregistrer une épreuve importée dans un exercice",
        description=(
            "Corps : `{enonce (HTML, remplace l'énoncé de l'exercice s'il est fourni), "
            "questions: [{text, type_question: \"qcm\"|\"texte\", points, bonne_reponse, "
            "choix: [{texte, est_correct}]}]}`. Correction automatique (QCM ou réponse "
            "courte). Tout ou rien."
        ),
        tags=["evaluation"],
        request=OpenApiTypes.OBJECT,
        responses={201: OpenApiTypes.OBJECT},
        examples=[*ERREURS_ECRITURE],
    ),
)
class ImporterEpreuveExerciceView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    @transaction.atomic
    def post(self, request, exercice_id):
        exercice = get_object_or_404(Exercice, pk=exercice_id)
        profil = _profil(request.user)
        if profil is None or exercice.cours.enseignant_principal != profil:
            return Response({"detail": "Seul l'enseignant principal du cours peut importer des questions."}, status=403)

        donnees = _ExerciceImport(data=request.data)
        donnees.is_valid(raise_exception=True)
        enonce = donnees.validated_data.get("enonce")
        if enonce:
            exercice.enonce = enonce
            exercice.save(update_fields=["enonce"])

        erreurs = {}
        nb = 0
        for j, q in enumerate(donnees.validated_data["questions"]):
            question = QuestionCreateSerializer(data=q)
            if not question.is_valid():
                erreurs[f"question {j + 1}"] = question.errors
                continue
            question.save(exercice=exercice)
            nb += 1
        if erreurs:
            transaction.set_rollback(True)
            return Response({"detail": "Certaines questions sont incomplètes.", "questions": erreurs}, status=400)
        exercice.nb_questions = exercice.questions.count()
        exercice.save(update_fields=["nb_questions"])
        return Response({"exercice_id": exercice.id, "nb_questions": nb}, status=status.HTTP_201_CREATED)


# ── Réponses directes : photo du développement, copie corrigée ───────────

EXTENSIONS_COPIE = (".pdf", ".jpg", ".jpeg", ".png", ".webp")
TAILLE_MAX = 15 * 1024 * 1024


@extend_schema_view(
    post=extend_schema(
        summary="Joindre la photo d'une réponse de devoir",
        description=(
            "Multipart, champ `photo`. L'élève joint la photo de son développement à une "
            "question à réponse directe, pendant la composition (soumission en cours). "
            "Une nouvelle photo remplace la précédente. DELETE la retire."
        ),
        tags=["evaluation"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_ECRITURE],
    ),
)
class PhotoReponseDevoirView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def _soumission_et_question(self, request, devoir_id, question_id):
        from apps.evaluation.models import QuestionDevoir, SoumissionDevoir

        question = get_object_or_404(QuestionDevoir, pk=question_id, devoir_id=devoir_id)
        soumission = SoumissionDevoir.objects.filter(
            utilisateur=request.user, devoir_id=devoir_id, statut="en_cours"
        ).first()
        return soumission, question

    def post(self, request, devoir_id, question_id):
        from apps.evaluation.models import ReponseDevoir

        soumission, question = self._soumission_et_question(request, devoir_id, question_id)
        if soumission is None:
            return Response({"detail": "Aucune composition en cours pour ce devoir."}, status=409)
        if question.type_question != "texte":
            return Response({"detail": "Une photo ne se joint qu'à une réponse directe."}, status=400)
        photo = request.FILES.get("photo")
        if photo is None:
            return Response({"detail": "Ajoutez une photo."}, status=400)
        if photo.size > TAILLE_MAX:
            return Response({"detail": "Photo trop lourde (15 Mo au plus)."}, status=400)
        reponse, _ = ReponseDevoir.objects.get_or_create(soumission=soumission, question=question)
        if reponse.photo:
            reponse.photo.delete(save=False)
        reponse.photo = photo
        reponse.save(update_fields=["photo"])
        return Response({"question_id": question.id, "photo_url": request.build_absolute_uri(reponse.photo.url)})

    def delete(self, request, devoir_id, question_id):
        from apps.evaluation.models import ReponseDevoir

        soumission, question = self._soumission_et_question(request, devoir_id, question_id)
        if soumission is None:
            return Response({"detail": "Aucune composition en cours pour ce devoir."}, status=409)
        reponse = ReponseDevoir.objects.filter(soumission=soumission, question=question).first()
        if reponse and reponse.photo:
            reponse.photo.delete(save=False)
            reponse.photo = None
            reponse.save(update_fields=["photo"])
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    post=extend_schema(
        summary="Déposer la copie corrigée d'un élève",
        description=(
            "Multipart, champ `fichier` (PDF ou image, 15 Mo au plus). L'enseignant dépose "
            "la copie de l'élève qu'il a annotée ; l'élève la voit dans son résultat. "
            "Une nouvelle copie remplace la précédente."
        ),
        tags=["evaluation"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_ECRITURE],
    ),
)
class CopieCorrigeeView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, soumission_id):
        from apps.evaluation.models import SoumissionDevoir

        soumission = get_object_or_404(SoumissionDevoir.objects.select_related("devoir"), pk=soumission_id)
        profil = _profil(request.user)
        if profil is None or not _profile_autorise_gerer_devoir(soumission.devoir, profil):
            return Response({"detail": "Seul l'enseignant du cours peut déposer une copie corrigée."}, status=403)
        fichier = request.FILES.get("fichier")
        if fichier is None:
            return Response({"detail": "Ajoutez la copie corrigée."}, status=400)
        if not fichier.name.lower().endswith(EXTENSIONS_COPIE):
            return Response({"detail": "Format accepté : PDF, JPG, PNG ou WEBP."}, status=400)
        if fichier.size > TAILLE_MAX:
            return Response({"detail": "Fichier trop lourd (15 Mo au plus)."}, status=400)
        if soumission.copie_corrigee:
            soumission.copie_corrigee.delete(save=False)
        soumission.copie_corrigee = fichier
        soumission.save(update_fields=["copie_corrigee"])
        return Response({"copie_corrigee": request.build_absolute_uri(soumission.copie_corrigee.url)})
