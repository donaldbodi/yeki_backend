import re
import unicodedata

from django.shortcuts import get_object_or_404

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from drf_spectacular.utils import (
    extend_schema,
    extend_schema_view,
    OpenApiParameter,
    OpenApiExample,
)
from drf_spectacular.types import OpenApiTypes

from apps.accounts.models import Profile
from apps.accounts.services import _nom_profil
from apps.core.models import ParametreSysteme
from apps.core.schema_examples import ERREURS_COURANTES
from apps.formation.models import Cours
from apps.repetiteurs.models import Repetiteur
from apps.repetiteurs.serializers import RepetiteurSerializer
from yeki.permissions import IsServiceClient


# P9.5 : le tarif en dur (`5000`) est corrigé — lu depuis `ParametreSysteme
# ['tarif_repetiteur_mensuel']` (même clé que `Repetiteur._tarif_repetiteur_
# defaut()`, déjà utilisée comme valeur par défaut du modèle), avec un
# repli sur la fiche `Repetiteur` du profil quand une existe (ville/tarif
# individualisés, éditables par le Service Client — voir
# RepetiteurFicheDetailView plus bas). La correspondance se fait
# sur la matière des cours assurés (principal ou secondaire) ET sur les
# fiches `Repetiteur` créées par le Service Client.


def _cle(texte) -> str:
    """Forme comparable : sans accents, casse ni ponctuation (« Yaoundé » = « YAOUNDE »)."""
    decompose = unicodedata.normalize("NFKD", str(texte or "")).lower()
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\W_]+", " ", sans_accents).split())


def _matiere_du_cours(cours) -> str:
    """`Cours.matiere` est facultatif et souvent vide : le titre fait alors foi."""
    return (cours.matiere or "").strip() or cours.titre.strip()


def _meme_ville(cherchee: str, ville) -> bool:
    """`cherchee` déjà normalisée ; tolère « Yaoundé - Bastos »."""
    return bool(cherchee) and f" {cherchee} " in f" {_cle(ville)} "


def _numero_international(telephone) -> str:
    chiffres = re.sub(r"\D", "", telephone or "")
    if not chiffres:
        return ""
    return f"+{chiffres}" if chiffres.startswith("237") else f"+237{chiffres}"


@extend_schema_view(
    get=extend_schema(
        summary="Rechercher des répétiteurs par matière",
        description=(
            "Recherche des enseignants (principaux et secondaires) validés "
            "répétiteurs par le Service Client (`is_repetiteur=True`) et "
            "disponibles à domicile pour une matière donnée, avec filtres "
            "optionnels par ville et niveau. Retourne pour chaque répétiteur son "
            "nom, les matières enseignées, un tarif (FCFA/mois — celui de sa "
            "fiche `Repetiteur` si le Service Client en a créé une pour ce "
            "cours, sinon `ParametreSysteme['tarif_repetiteur_mensuel']`), son "
            "contact WhatsApp et un modèle de message pré-rempli."
        ),
        tags=["repetiteurs"],
        parameters=[
            OpenApiParameter(
                "cours_id",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=False,
                description="Cours d'où part la recherche : fixe la matière (son titre si `matiere` est vide).",
            ),
            OpenApiParameter(
                "matiere",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description="Matière recherchée (obligatoire sans `cours_id`).",
            ),
            OpenApiParameter(
                "ville",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description="Filtre optionnel par ville.",
            ),
            OpenApiParameter(
                "niveau",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description="Niveau recherché, utilisé seulement si le profil connecté n'en a pas.",
            ),
        ],
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
        examples=[
            OpenApiExample(
                name="Résultats de recherche",
                summary="Réponse 200",
                value={
                    "matiere": "Maths",
                    "total": 1,
                    "repetiteurs": [
                        {
                            "id": 7,
                            "nom": "Jean Mbarga",
                            "username": "jmbarga",
                            "matiere": "Maths",
                            "matieres": ["Maths", "Physique"],
                            "tarif": 7500,
                            "whatsapp": "+237690000000",
                            "avatar": "https://api.yeki.cm/media/avatars/jmbarga.jpg",
                            "ville": "Yaounde",
                            "disponible": True,
                            "niveau": "Terminale",
                        }
                    ],
                    "tarif_mensuel": 7500,
                    "message_whatsapp_template": "Bonjour, je souhaite prendre des cours de maths avec vous à domicile.",
                },
                response_only=True,
                status_codes=["200"],
            ),
            OpenApiExample(
                name="Paramètre manquant",
                summary="Réponse 400 — matière absente",
                value={"detail": "Le paramètre 'matiere' ou 'cours_id' est requis."},
                response_only=True,
                status_codes=["400"],
            ),
            *ERREURS_COURANTES,
        ],
    ),
)
class RepetiteursSearchView(APIView):
    """
    GET /api/repetiteurs/search/?cours_id=42&ville=Yaounde
    Recherche des enseignants (principaux et secondaires) par matière.

    Rectification (demande explicite) : "matière" et "niveau" ne sont plus
    des champs saisis par l'apprenant — la matière est celle du COURS
    d'où la recherche est ouverte (`cours_id`, dérive `matiere` côté
    serveur), le niveau est celui du PROFIL de l'apprenant connecté
    (jamais un texte libre). `matiere`/`niveau` restent acceptés en
    paramètre direct pour compatibilité (ex. appel sans contexte de
    cours), mais `cours_id` prime dès qu'il est fourni. Seule "ville"
    reste un vrai filtre choisi par l'apprenant.

    Retourne :
    - nom, matière, tarif (FCFA/mois, ParametreSysteme ou fiche Repetiteur), numéro WhatsApp, ville
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        cours_contexte = None
        cours_id = request.query_params.get("cours_id", "")
        if cours_id.isdigit():
            cours_contexte = Cours.objects.filter(pk=cours_id).first()

        if cours_contexte is not None:
            matiere = _matiere_du_cours(cours_contexte)
        else:
            matiere = request.query_params.get("matiere", "").strip()
        if not matiere:
            return Response({"detail": "Le paramètre 'matiere' ou 'cours_id' est requis."}, status=400)

        cle_matiere = _cle(matiere)
        ville = _cle(request.query_params.get("ville", ""))

        # Niveau du profil connecté (jamais un texte libre transmis par le
        # client), repli sur le paramètre pour un appel sans niveau de profil.
        profile_appelant = getattr(request.user, "profile", None)
        niveau = _cle(
            getattr(profile_appelant, "niveau", None) or request.query_params.get("niveau", "")
        )

        def correspond(cours, *, filtrer_niveau=True):
            """Le cours d'où part la recherche compte toujours ; les autres
            doivent porter sur la même matière et le même niveau."""
            if cours_contexte is not None and cours.pk == cours_contexte.pk:
                return True
            if _cle(_matiere_du_cours(cours)) != cle_matiere:
                return False
            return not (filtrer_niveau and niveau) or _cle(cours.niveau) == niveau

        tarif_defaut = int(ParametreSysteme.get("tarif_repetiteur_mensuel", default=7500))

        # is_repetiteur=True (P2.1) : validé par le Service Client — arbitrage
        # tranché par l'utilisateur, appliqué aux deux grades (principal et
        # secondaire) plutôt que d'exclure l'enseignant principal.
        profils = (
            Profile.objects.filter(
                user_type__in=["enseignant_principal", "enseignant"],
                is_active=True,
                is_repetiteur=True,
            )
            .select_related("user")
            .prefetch_related(
                "cours_principal__departement",
                "cours_secondaires",
                "fiches_repetiteur__cours",
            )
        )

        resultats = []
        for profil in profils:
            cours_principaux = list(profil.cours_principal.all())
            cours_assures = [
                c for c in [*cours_principaux, *profil.cours_secondaires.all()] if correspond(c)
            ]
            # Une fiche est un rattachement explicite par le Service Client :
            # elle suffit, même si l'enseignant n'est pas affecté au cours.
            fiches = [
                f
                for f in profil.fiches_repetiteur.all()
                if correspond(f.cours, filtrer_niveau=False)
            ]
            if not cours_assures and not fiches:
                continue

            fiches_disponibles = [f for f in fiches if f.disponible]
            if fiches and not fiches_disponibles:
                continue
            # Fiche de la ville demandée en priorité (villes différentes possibles).
            fiches_disponibles.sort(key=lambda f: not _meme_ville(ville, f.ville))
            fiche = fiches_disponibles[0] if fiches_disponibles else None

            ville_affichee = (fiche.ville if fiche is not None else profil.ville) or ""
            # Ville inconnue : gardé (l'apprenant passe par le Service Client,
            # qui confirme), mais classé après les villes qui correspondent.
            if ville and ville_affichee.strip() and not _meme_ville(ville, ville_affichee):
                if not any(_meme_ville(ville, c.departement.ville) for c in cours_principaux):
                    continue

            telephone = fiche.telephone if fiche is not None else profil.phone
            resultats.append(
                {
                    "id": profil.id,
                    "nom": _nom_profil(profil),
                    "username": profil.user.username,
                    "matiere": matiere,
                    "matieres": list(
                        dict.fromkeys(
                            _matiere_du_cours(c) for c in [*cours_assures, *(f.cours for f in fiches)]
                        )
                    ),
                    "tarif": fiche.tarif_mensuel if fiche is not None else tarif_defaut,
                    "whatsapp": _numero_international(telephone),
                    "avatar": (
                        request.build_absolute_uri(profil.avatar.url) if profil.avatar else None
                    ),
                    "ville": ville_affichee,
                    "disponible": True,
                    "niveau": profil.niveau or "",
                }
            )

        resultats.sort(key=lambda r: (bool(ville) and not r["ville"].strip(), _cle(r["nom"])))

        return Response(
            {
                "matiere": matiere,
                "total": len(resultats),
                "repetiteurs": resultats,
                "tarif_mensuel": tarif_defaut,
                "message_whatsapp_template": f"Bonjour, je souhaite prendre des cours de {matiere} avec vous à domicile.",
            },
            status=200,
        )


# ═══════════════════════════════════════════════════════════════════════
# ADMINISTRATION (Service Client) — P9.5, n'existait pas avant ce ticket.
# ═══════════════════════════════════════════════════════════════════════


@extend_schema_view(
    patch=extend_schema(
        summary="Basculer is_repetiteur (Service Client)",
        description=(
            "Bascule la validation « répétiteur » d'un profil enseignant. Un "
            "passage à `False` désactive en cascade ses fiches `Repetiteur` "
            "(signal existant, apps/accounts/signals.py) SANS les supprimer."
        ),
        tags=["repetiteurs"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class RepetiteurToggleView(APIView):
    """
    PATCH /api/repetiteurs/admin/<profile_id>/toggle/
    Body: { "is_repetiteur": true|false }

    Bascule la validation "répétiteur" d'un profil enseignant. Un passage
    à `False` désactive en cascade ses fiches `Repetiteur` (signal déjà
    existant, apps/accounts/signals.py) SANS les supprimer (règle 5).
    """

    permission_classes = [IsServiceClient]

    def patch(self, request, profile_id):
        profil = get_object_or_404(
            Profile.objects.select_related("user"),
            pk=profile_id,
            user_type__in=["enseignant", "enseignant_principal"],
        )
        valeur = request.data.get("is_repetiteur")
        if not isinstance(valeur, bool):
            return Response({"detail": "is_repetiteur (bool) est obligatoire."}, status=400)

        profil.is_repetiteur = valeur
        profil.save(update_fields=["is_repetiteur"])
        return Response({"id": profil.id, "is_repetiteur": profil.is_repetiteur})


@extend_schema_view(
    get=extend_schema(
        summary="Candidats répétiteurs (Service Client)",
        description=(
            "Liste les enseignants (principaux et secondaires) avec leur "
            "statut `is_repetiteur` et leurs fiches `Repetiteur` existantes — "
            "vue d'ensemble avant bascule/édition. Filtrable par `is_repetiteur`."
        ),
        tags=["repetiteurs"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class RepetiteurCandidatsListView(APIView):
    """
    GET /api/repetiteurs/admin/candidats/?is_repetiteur=true|false
    Liste les enseignants (principaux et secondaires) avec leur statut
    `is_repetiteur` et leurs fiches `Repetiteur` existantes — vue
    d'ensemble pour le Service Client avant bascule/édition.
    """

    permission_classes = [IsServiceClient]

    def get(self, request):
        qs = (
            Profile.objects.filter(user_type__in=["enseignant", "enseignant_principal"], is_active=True)
            .select_related("user")
            .order_by("user__username")
        )
        filtre = request.query_params.get("is_repetiteur")
        if filtre is not None:
            qs = qs.filter(is_repetiteur=filtre.lower() == "true")

        candidats = []
        for profil in qs:
            fiches = Repetiteur.objects.filter(enseignant=profil).select_related("cours")
            candidats.append(
                {
                    "id": profil.id,
                    "nom": _nom_profil(profil),
                    "username": profil.user.username,
                    "is_repetiteur": profil.is_repetiteur,
                    "fiches": RepetiteurSerializer(fiches, many=True).data,
                }
            )
        return Response({"candidats": candidats})


@extend_schema_view(
    get=extend_schema(
        summary="Lister les fiches répétiteur (Service Client)",
        tags=["repetiteurs"],
        responses={200: RepetiteurSerializer(many=True)},
    ),
    post=extend_schema(
        summary="Ajouter une fiche répétiteur (Service Client)",
        description=(
            "« Ajouter à un cours » : crée une fiche `Repetiteur` pour un "
            "enseignant DÉJÀ validé (`is_repetiteur=True` — basculer avant, "
            "sinon 400)."
        ),
        tags=["repetiteurs"],
        request=RepetiteurSerializer,
        responses={201: RepetiteurSerializer},
        examples=[*ERREURS_COURANTES],
    ),
)
class RepetiteurFicheListCreateView(APIView):
    """
    GET  /api/repetiteurs/admin/fiches/  — toutes les fiches.
    POST /api/repetiteurs/admin/fiches/  — « ajouter à un cours ».
    Body POST: { "enseignant": <profile_id>, "cours": <cours_id>,
                 "ville": "...", "telephone": "...", "tarif_mensuel": 7500 }
    """

    permission_classes = [IsServiceClient]

    def get(self, request):
        qs = Repetiteur.objects.select_related("enseignant__user", "cours").order_by("-created_at")
        return Response(RepetiteurSerializer(qs, many=True).data)

    def post(self, request):
        serializer = RepetiteurSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enseignant = serializer.validated_data["enseignant"]
        if not enseignant.is_repetiteur:
            return Response(
                {
                    "detail": (
                        "Cet enseignant n'est pas encore validé répétiteur "
                        "(basculer is_repetiteur avant de lui ajouter une fiche)."
                    )
                },
                status=400,
            )
        serializer.save()
        return Response(serializer.data, status=201)


@extend_schema_view(
    patch=extend_schema(
        summary="Éditer une fiche répétiteur (Service Client)",
        description="Édite ville/tarif_mensuel/disponible/telephone d'une fiche existante.",
        tags=["repetiteurs"],
        request=RepetiteurSerializer,
        responses={200: RepetiteurSerializer},
        examples=[*ERREURS_COURANTES],
    ),
    delete=extend_schema(
        summary="Retirer une fiche répétiteur d'un cours (Service Client)",
        tags=["repetiteurs"],
        responses={204: None},
        examples=[*ERREURS_COURANTES],
    ),
)
class RepetiteurFicheDetailView(APIView):
    """
    PATCH  /api/repetiteurs/admin/fiches/<pk>/  — éditer ville/tarif/disponible.
    DELETE /api/repetiteurs/admin/fiches/<pk>/  — « retirer d'un cours ».
    """

    permission_classes = [IsServiceClient]

    def patch(self, request, pk):
        fiche = get_object_or_404(Repetiteur, pk=pk)
        serializer = RepetiteurSerializer(fiche, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        fiche = get_object_or_404(Repetiteur, pk=pk)
        fiche.delete()
        return Response(status=204)
