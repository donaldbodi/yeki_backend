from datetime import date

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.templatetags.static import static

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated

from drf_spectacular.utils import (
    extend_schema,
    extend_schema_view,
    OpenApiParameter,
    OpenApiExample,
)
from drf_spectacular.types import OpenApiTypes

from apps.core import frequentation
from apps.core.models import HistoriqueActivite, AppVersion, ParametreSysteme
from apps.core.vitrine_textes import LANGUES as LANGUES_VITRINE, TEXTES as TEXTES_VITRINE, langue_de
from apps.core.pagination import PaginatedListMixin
from apps.core.serializers import (
    HistoriqueActiviteSerializer,
    AppVersionSerializer,
    AppVersionCreateSerializer,
)
from apps.core.schema_examples import (
    ERREURS_COURANTES,
    ERREURS_ECRITURE,
    EXEMPLE_PAGINATION,
    PARAMS_PAGINATION,
)


# ── Site vitrine (yekigroupe.com) et référencement ─────────────────────────
DOMAINE_PRINCIPAL = "yekigroupe.com"
URL_SITE = f"https://{DOMAINE_PRINCIPAL}"
URL_YEKI_WEB = "https://app.yekigroupe.com"
# Hors du domaine principal (ex. adresse technique sslip.io), l'adresse
# Firebase d'origine de Yéki Web reste toujours joignable.
URL_YEKI_WEB_SECOURS = "https://yeki-84b1a.web.app"
APK_PAR_DEFAUT = "app/yeki-v.1.0.3.apk"


def _hote(request) -> str:
    return request.get_host().split(":")[0].lower()


def _derniere_version(platform):
    return (
        AppVersion.objects.filter(platform=platform, is_active=True, canal="stable")
        .order_by("-version_code")
        .first()
    )


def landing(request):
    langue = langue_de(request)
    frequentation.enregistrer(request, "site")
    t = TEXTES_VITRINE[langue]
    version = _derniere_version("android")
    apk_url = (version.download_url if version else "") or static(APK_PAR_DEFAUT)
    sur_domaine = _hote(request) in (DOMAINE_PRINCIPAL, f"www.{DOMAINE_PRINCIPAL}")
    url_web = URL_YEKI_WEB if sur_domaine else URL_YEKI_WEB_SECOURS

    # Une carte par plateforme ; une version absente de la base s'affiche
    # « Bientôt disponible » au clic (jamais de lien mort).
    plateformes = []
    for code in ("android", "ios", "desktop", "web"):
        nom, systeme, action = t["plateformes"][code]
        if code == "android":
            url, numero = reverse("telecharger-android") if version or apk_url else "", (version.version_name if version else "")
        elif code == "web":
            url, numero = url_web, ""
        else:
            v = _derniere_version(code)
            url, numero = (v.download_url, v.version_name) if v and v.download_url else ("", "")
        plateformes.append(
            {"code": code, "nom": nom, "systeme": systeme, "action": action, "url": url, "version": numero}
        )

    contexte = {
        "t": t,
        "langue": langue,
        "autre_langue": "en" if langue == "fr" else "fr",
        "url_site": URL_SITE,
        "url_yeki_web": url_web,
        "apk_url": apk_url,
        "apk_url_absolu": apk_url if apk_url.startswith("http") else f"{URL_SITE}{apk_url}",
        "version_android": (version.version_name if version else "") or "v1.0.3",
        "plateformes": plateformes,
        "google_site_verification": settings.GOOGLE_SITE_VERIFICATION,
    }
    reponse = render(request, "landing-page.html", contexte)
    if request.GET.get("lang") in LANGUES_VITRINE:
        reponse.set_cookie("yeki_lang", langue, max_age=365 * 24 * 3600, samesite="Lax")
    return reponse


def robots_txt(request):
    # Seul le domaine principal est indexable : l'adresse technique (sslip.io)
    # et le sous-domaine API ne doivent pas concurrencer yekigroupe.com.
    if _hote(request) == DOMAINE_PRINCIPAL:
        lignes = [
            "User-agent: *",
            "Allow: /",
            "Disallow: /api/",
            "Disallow: /admin/",
            "",
            f"Sitemap: {URL_SITE}/sitemap.xml",
        ]
    else:
        lignes = ["User-agent: *", "Disallow: /"]
    return HttpResponse("\n".join(lignes) + "\n", content_type="text/plain; charset=utf-8")


# ── Documents légaux (site et liens depuis l'application) ─────────────
DOCUMENTS_LEGAUX = {
    "confidentialite": (
        "Politique de confidentialité",
        "Quelles données Yéki collecte, pourquoi, avec qui elles sont partagées et comment exercer vos droits.",
    ),
    "conditions": (
        "Conditions générales d'utilisation",
        "Règles d'utilisation de Yéki : compte, mode gratuit, abonnements, paiements, Yéki IA, forum et épreuves.",
    ),
}
DATE_DOCUMENTS_LEGAUX = "23 décembre 2026"
# Date propre à chaque document quand il est modifié seul.
DATES_DOCUMENTS_LEGAUX = {"conditions": "27 décembre 2026"}


def document_legal(request, page):
    titre, description = DOCUMENTS_LEGAUX[page]
    contexte = {
        "page": page,
        "titre": titre,
        "description": description,
        "date_vigueur": DATES_DOCUMENTS_LEGAUX.get(page, DATE_DOCUMENTS_LEGAUX),
        "url_site": URL_SITE,
    }
    return render(request, f"legal/{page}.html", contexte)


def confidentialite(request):
    return document_legal(request, "confidentialite")


def conditions(request):
    return document_legal(request, "conditions")


def sitemap_xml(request):
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{URL_SITE}/</loc><lastmod>{date.today().isoformat()}</lastmod>"
        "<changefreq>weekly</changefreq><priority>1.0</priority></url>\n"
        + "".join(
            f"  <url><loc>{URL_SITE}/{page}/</loc><changefreq>yearly</changefreq><priority>0.3</priority></url>\n"
            for page in DOCUMENTS_LEGAUX
        )
        + "</urlset>\n"
    )
    return HttpResponse(xml, content_type="application/xml; charset=utf-8")


@extend_schema_view(
    get=extend_schema(
        summary="Historique d'activité de l'utilisateur connecté",
        description=(
            "Liste paginée des événements d'activité (créations, modifications, "
            "corrections, etc.) enregistrés pour l'utilisateur connecté, du plus "
            "récent au plus ancien. Peut être filtrée par code d'action précis, "
            "par catégorie fonctionnelle (cours, modules, lecons, devoirs, "
            "exercices, olympiades, enseignants, departements, corrections) ou "
            "depuis une date donnée."
        ),
        tags=["core"],
        parameters=[
            *PARAMS_PAGINATION,
            OpenApiParameter(
                "action",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description="Filtre sur un code d'action exact (ex : 'course_created').",
            ),
            OpenApiParameter(
                "category",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description=(
                    "Filtre par catégorie fonctionnelle : cours, modules, lecons, "
                    "devoirs, exercices, olympiades, enseignants, departements, corrections."
                ),
            ),
            OpenApiParameter(
                "depuis",
                OpenApiTypes.DATE,
                OpenApiParameter.QUERY,
                required=False,
                description="Ne retourne que les activités depuis cette date (format AAAA-MM-JJ).",
            ),
        ],
        responses={200: HistoriqueActiviteSerializer(many=True)},
        examples=[EXEMPLE_PAGINATION, *ERREURS_COURANTES],
    ),
)
class HistoriqueActiviteView(PaginatedListMixin, APIView):
    permission_classes = [IsAuthenticated]

    CATEGORIES = {
        "cours": ["course_created", "course_modified", "course_deleted"],
        "modules": ["module_created", "module_modified", "module_deleted"],
        "lecons": ["lesson_created", "lesson_modified", "lesson_deleted"],
        "devoirs": ["homework_created", "homework_modified", "homework_graded"],
        "exercices": ["exercise_created", "question_added"],
        "olympiades": ["olympiad_created", "olympiad_closed", "ranking_computed"],
        "enseignants": [
            "teacher_assigned",
            "teacher_changed",
            "secondary_added",
            "secondary_removed",
            # Actions Admin Général (apps/accounts/views/admin_enseignants.py)
            # — bug corrigé : absentes ici, le filtre "Enseignants" renvoyait
            # toujours une liste vide pour l'admin général alors que
            # enregistrer_activite() écrit bien ces lignes.
            "teacher_activated",
            "teacher_deactivated",
            "teacher_type_changed",
            "teacher_modified",
        ],
        "departements": ["department_created", "cadre_assigned"],
        "corrections": ["submission_graded", "homework_graded"],
    }

    def get(self, request):
        qs = HistoriqueActivite.objects.filter(user=request.user).order_by("-timestamp")

        action_param = request.query_params.get("action")
        if action_param:
            qs = qs.filter(action=action_param)

        category_param = request.query_params.get("category", "").lower()
        if category_param and category_param in self.CATEGORIES:
            from django.db.models import Q

            q = Q()
            for a in self.CATEGORIES[category_param]:
                q |= Q(action=a)
            qs = qs.filter(q)

        depuis_param = request.query_params.get("depuis")
        if depuis_param:
            try:
                from datetime import datetime

                depuis_dt = datetime.strptime(depuis_param, "%Y-%m-%d")
                qs = qs.filter(timestamp__date__gte=depuis_dt.date())
            except ValueError:
                pass

        page = self.paginate_queryset(qs)
        serializer = HistoriqueActiviteSerializer(page, many=True)
        return self.get_paginated_response(serializer.data)


@extend_schema_view(
    get=extend_schema(
        summary="Statistiques d'activité de l'utilisateur connecté",
        description=(
            "Retourne des compteurs agrégés sur l'historique d'activité de "
            "l'utilisateur connecté : total, activité de la semaine et du mois "
            "en cours, répartition par catégorie fonctionnelle et date de la "
            "dernière activité enregistrée."
        ),
        tags=["core"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[
            OpenApiExample(
                name="Statistiques",
                summary="Réponse 200",
                value={
                    "total": 42,
                    "cette_semaine": 5,
                    "ce_mois": 12,
                    "categories": {
                        "cours": 3,
                        "modules": 1,
                        "lecons": 2,
                        "devoirs": 4,
                        "exercices": 1,
                        "olympiades": 0,
                        "enseignants": 0,
                        "corrections": 1,
                    },
                    "derniere_activite": "2026-07-16T10:00:00Z",
                },
                response_only=True,
                status_codes=["200"],
            ),
            *ERREURS_COURANTES,
        ],
    ),
)
class HistoriqueStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.utils import timezone
        from datetime import timedelta

        now = timezone.now()
        total = HistoriqueActivite.objects.filter(user=request.user).count()

        semaine_debut = now - timedelta(days=7)
        cette_semaine = HistoriqueActivite.objects.filter(
            user=request.user, timestamp__gte=semaine_debut
        ).count()

        mois_debut = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ce_mois = HistoriqueActivite.objects.filter(
            user=request.user, timestamp__gte=mois_debut
        ).count()

        category_map = {
            "cours": ["course_created", "course_modified", "course_deleted"],
            "modules": ["module_created", "module_modified", "module_deleted"],
            "lecons": ["lesson_created", "lesson_modified", "lesson_deleted"],
            "devoirs": ["homework_created", "homework_modified", "homework_graded"],
            "exercices": ["exercise_created", "question_added"],
            "olympiades": ["olympiad_created", "olympiad_closed", "ranking_computed"],
            "enseignants": [
                "teacher_assigned",
                "teacher_changed",
                "secondary_added",
                "secondary_removed",
            ],
            "corrections": ["submission_graded", "homework_graded"],
        }
        categories_count = {}
        for cat, actions in category_map.items():
            categories_count[cat] = HistoriqueActivite.objects.filter(
                user=request.user, action__in=actions
            ).count()

        derniere = (
            HistoriqueActivite.objects.filter(user=request.user).order_by("-timestamp").first()
        )

        return Response(
            {
                "total": total,
                "cette_semaine": cette_semaine,
                "ce_mois": ce_mois,
                "categories": categories_count,
                "derniere_activite": derniere.timestamp.isoformat() if derniere else None,
            },
            status=status.HTTP_200_OK,
        )


@extend_schema_view(
    get=extend_schema(
        summary="Dernière version disponible de l'application",
        description=(
            "Retourne la dernière version active publiée pour une plateforme "
            "donnée (android/ios/web), avec indication (`is_update_available`) si "
            "une mise à jour est disponible par rapport à `current_version`. Si "
            "aucune version n'est enregistrée en base, une version par défaut "
            "(v1.0.0) est renvoyée. Accessible sans authentification (vérification "
            "au démarrage de l'application)."
        ),
        tags=["core"],
        parameters=[
            OpenApiParameter(
                "platform",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description="Plateforme cible : 'android' (défaut), 'ios' ou 'web'.",
            ),
            OpenApiParameter(
                "current_version",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=False,
                description="Code de version actuellement installé, pour calculer is_update_available.",
            ),
        ],
        responses={200: OpenApiTypes.OBJECT},
        examples=[
            OpenApiExample(
                name="Version enregistrée",
                summary="Réponse 200 — version trouvée en base",
                value={
                    "id": 3,
                    "platform": "android",
                    "version_code": 12,
                    "version_name": "v1.2.0",
                    "download_url": "https://cdn.yeki.cm/app.apk",
                    "changelog": "Corrections de bugs.",
                    "min_version_code": 10,
                    "force_update": False,
                    "is_active": True,
                    "file_size": 15000000,
                    "release_date": "2026-06-01",
                    "created_at": "2026-06-01T08:00:00Z",
                    "is_update_available": True,
                },
                response_only=True,
                status_codes=["200"],
            ),
            OpenApiExample(
                name="Version par défaut",
                summary="Réponse 200 — aucune version en base",
                value={
                    "platform": "android",
                    "version_code": 1,
                    "version_name": "v1.0.0",
                    "download_url": "",
                    "changelog": "Version initiale",
                    "min_version_code": 1,
                    "force_update": False,
                    "is_active": True,
                    "is_update_available": False,
                },
                response_only=True,
                status_codes=["200"],
            ),
        ],
    ),
)
class LatestVersionView(APIView):
    """
    GET /api/latest-version/
    Retourne la dernière version disponible pour une plateforme.

    Paramètres query:
    - platform: 'android' | 'ios' | 'web' (défaut: 'android')
    - current_version: int (optionnel, pour vérifier si une mise à jour est disponible)
    """

    permission_classes = [AllowAny]

    def get(self, request):
        platform = request.query_params.get("platform", "android")
        canal = request.query_params.get("canal", "stable")
        current_version = request.query_params.get("current_version")

        try:
            # Récupérer la dernière version active de ce canal — sans ce
            # filtre, une version beta plus récente serait proposée à un
            # client stable dès que son version_code dépasse le sien (P12.1).
            version = AppVersion.objects.filter(
                platform=platform, canal=canal, is_active=True
            ).latest("version_code")

            # Si current_version est fourni, vérifier si une mise à jour est nécessaire
            is_update_available = False
            if current_version:
                try:
                    current = int(current_version)
                    is_update_available = version.version_code > current
                except (ValueError, TypeError):
                    is_update_available = True

            data = AppVersionSerializer(version).data
            data["is_update_available"] = is_update_available

            return Response(data, status=status.HTTP_200_OK)

        except AppVersion.DoesNotExist:
            # Version par défaut si rien n'existe
            return Response(
                {
                    "platform": platform,
                    "version_code": 1,
                    "version_name": "v1.0.0",
                    "download_url": "",
                    "changelog": "Version initiale",
                    "min_version_code": 1,
                    "force_update": False,
                    "is_active": True,
                    "is_update_available": False,
                },
                status=status.HTTP_200_OK,
            )


@extend_schema_view(
    post=extend_schema(
        summary="Créer une nouvelle version d'application (admin)",
        description=(
            "Enregistre une nouvelle version pour une plateforme donnée et "
            "désactive automatiquement les anciennes versions actives de la "
            "même plateforme. Réservé aux utilisateurs staff (`is_staff=True`) ; "
            "les autres utilisateurs reçoivent une erreur 403."
        ),
        tags=["core"],
        request=AppVersionCreateSerializer,
        responses={201: AppVersionSerializer},
        examples=[*ERREURS_ECRITURE],
    ),
)
class AdminVersionCreateView(APIView):
    """
    POST /api/admin/versions/
    Crée une nouvelle version (réservé admin)
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # Vérifier que l'utilisateur est admin
        if not request.user.is_staff:
            return Response(
                {"detail": "Permission refusée. Admin requis."}, status=status.HTTP_403_FORBIDDEN
            )

        serializer = AppVersionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Désactiver les anciennes versions de la même plateforme
        platform = serializer.validated_data["platform"]
        AppVersion.objects.filter(platform=platform, is_active=True).update(is_active=False)

        version = serializer.save()
        return Response(AppVersionSerializer(version).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(
        summary="Lister toutes les versions d'application (admin)",
        description=(
            "Liste paginée de toutes les versions enregistrées, triées par code "
            "de version décroissant. Réservé aux utilisateurs staff "
            "(`is_staff=True`) ; les autres utilisateurs reçoivent une erreur 403."
        ),
        tags=["core"],
        parameters=[*PARAMS_PAGINATION],
        responses={200: AppVersionSerializer(many=True)},
        examples=[EXEMPLE_PAGINATION, *ERREURS_COURANTES],
    ),
)
class AdminVersionListView(PaginatedListMixin, APIView):
    """
    GET /api/admin/versions/
    Liste toutes les versions (réservé admin)
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return Response(
                {"detail": "Permission refusée. Admin requis."}, status=status.HTTP_403_FORBIDDEN
            )

        versions = AppVersion.objects.all().order_by("-version_code")
        page = self.paginate_queryset(versions)
        serializer = AppVersionSerializer(page, many=True)
        return self.get_paginated_response(serializer.data)


@extend_schema_view(
    get=extend_schema(
        summary="Vérifier la disponibilité d'une mise à jour",
        description=(
            "Compare `current_version` (obligatoire) à la dernière version "
            "active de la plateforme et indique si une mise à jour est "
            "disponible. Accessible sans authentification."
        ),
        tags=["core"],
        parameters=[
            OpenApiParameter(
                "platform",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description="Plateforme cible : 'android' (défaut), 'ios' ou 'web'.",
            ),
            OpenApiParameter(
                "current_version",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=True,
                description="Code de version actuellement installé.",
            ),
        ],
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
        examples=[
            OpenApiExample(
                name="Mise à jour disponible",
                summary="Réponse 200 — mise à jour disponible",
                value={
                    "update_available": True,
                    "version": {
                        "id": 3,
                        "platform": "android",
                        "version_code": 12,
                        "version_name": "v1.2.0",
                        "download_url": "https://cdn.yeki.cm/app.apk",
                        "changelog": "Corrections de bugs.",
                        "min_version_code": 10,
                        "force_update": False,
                        "is_active": True,
                    },
                },
                response_only=True,
                status_codes=["200"],
            ),
            OpenApiExample(
                name="À jour",
                summary="Réponse 200 — déjà à jour",
                value={
                    "update_available": False,
                    "message": "Vous utilisez déjà la dernière version.",
                },
                response_only=True,
                status_codes=["200"],
            ),
            OpenApiExample(
                name="Paramètre manquant",
                summary="Réponse 400 — current_version absent ou invalide",
                value={"detail": "current_version est requis"},
                response_only=True,
                status_codes=["400"],
            ),
        ],
    ),
)
class CheckUpdateView(APIView):
    """
    GET /api/check-update/
    Vérifie si une mise à jour est disponible pour la version actuelle.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        platform = request.query_params.get("platform", "android")
        canal = request.query_params.get("canal", "stable")
        current_version = request.query_params.get("current_version")

        if not current_version:
            return Response(
                {"detail": "current_version est requis"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            current = int(current_version)
            version = AppVersion.objects.filter(
                platform=platform, canal=canal, is_active=True
            ).latest("version_code")

            if version.version_code > current:
                return Response(
                    {
                        "update_available": True,
                        "version": AppVersionSerializer(version).data,
                    },
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    {
                        "update_available": False,
                        "message": "Vous utilisez déjà la dernière version.",
                    },
                    status=status.HTTP_200_OK,
                )

        except AppVersion.DoesNotExist:
            return Response(
                {"update_available": False, "message": "Version non trouvée."},
                status=status.HTTP_200_OK,
            )
        except ValueError:
            return Response(
                {"detail": "current_version doit être un entier"},
                status=status.HTTP_400_BAD_REQUEST,
            )


@extend_schema_view(
    get=extend_schema(
        summary="Vérification de version obligatoire + informations pour mise à jour sécurisée (P12.1)",
        description=(
            "Contrat honoré tel qu'anticipé côté Flutter (`update_service.dart`, "
            "`checkMandatoryVersion()`) : indique si le build installé est en-dessous "
            "du minimum requis (`obligatoire`), et fournit tout le nécessaire pour "
            "télécharger + vérifier + installer la mise à jour côté client "
            "(`checksum_sha256` notamment). Accessible sans authentification."
        ),
        tags=["core"],
        parameters=[
            OpenApiParameter(
                "plateforme",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description="Plateforme cible : 'android' (défaut), 'ios', 'web' ou 'desktop'.",
            ),
            OpenApiParameter(
                "canal",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=False,
                description="Canal de diffusion : 'stable' (défaut), 'beta' ou 'alpha'.",
            ),
            OpenApiParameter(
                "build",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=True,
                description="Numéro de build (version_code) actuellement installé.",
            ),
        ],
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    ),
)
class AppVersionCheckView(APIView):
    """
    GET /api/app/version/
    Vérification de version obligatoire (P12.1) — contrat déjà anticipé
    côté Flutter (`checkMandatoryVersion()`), honoré ici sans renommer
    les paramètres/champs déjà écrits (`plateforme`, `build`,
    `obligatoire`, `message`).
    """

    permission_classes = [AllowAny]

    def get(self, request):
        plateforme = request.query_params.get("plateforme", "android")
        canal = request.query_params.get("canal", "stable")
        build = request.query_params.get("build")

        if not build:
            return Response({"detail": "build est requis"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            build_actuel = int(build)
        except ValueError:
            return Response(
                {"detail": "build doit être un entier"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            version = AppVersion.objects.filter(
                platform=plateforme, canal=canal, is_active=True
            ).latest("version_code")
        except AppVersion.DoesNotExist:
            return Response(
                {
                    "obligatoire": False,
                    "message": "Aucune version publiée pour cette plateforme.",
                    "mise_a_jour_disponible": False,
                },
                status=status.HTTP_200_OK,
            )

        obligatoire = build_actuel < version.min_version_code
        mise_a_jour_disponible = build_actuel < version.version_code

        data = {
            "obligatoire": obligatoire,
            "message": (
                "Une mise à jour est requise pour continuer."
                if obligatoire
                else "Une mise à jour est disponible."
                if mise_a_jour_disponible
                else "Vous utilisez déjà la dernière version."
            ),
            "mise_a_jour_disponible": mise_a_jour_disponible,
            "version_code": version.version_code,
            "version_name": version.version_name,
            "download_url": version.download_url,
            "file_size": version.file_size,
            "checksum_sha256": version.checksum_sha256,
            "canal": version.canal,
            "changelog": version.changelog,
        }
        return Response(data, status=status.HTTP_200_OK)


# ── Paiement manuel : numéros du Service Client ────────────────────
# L'administrateur général renseigne les numéros Orange Money et MTN MoMo
# du Service Client et le nom affiché à l'opération. Les codes USSD en
# découlent :
# - Orange accepte un code complet, montant compris : l'app remplace
#   `{montant}` par le montant saisi ;
# - MTN n'accepte que `*126#`, l'app détaille ensuite les étapes.
USSD_MTN_MOMO = "*126#"
CLES_PAIEMENT_SERVICE_CLIENT = ("numero_depot_orange", "numero_depot_mtn", "nom_affiche_depot")


def ussd_orange_money():
    numero = ParametreSysteme.get("numero_depot_orange", default="")
    if numero:
        return f"#150*1*1*{numero}*{{montant}}*2*1#"
    # Numéro pas encore renseigné : ancien modèle saisi dans l'admin Django.
    return ParametreSysteme.get("ussd_orange_money", default="")


def _numero_camerounais(valeur):
    """9 chiffres commençant par 6 ; espaces, tirets et indicatif 237 tolérés."""
    chiffres = "".join(c for c in str(valeur) if c.isdigit())
    if len(chiffres) == 12 and chiffres.startswith("237"):
        chiffres = chiffres[3:]
    if len(chiffres) != 9 or not chiffres.startswith("6"):
        return None
    return chiffres


@extend_schema_view(
    get=extend_schema(
        summary="Numéros de paiement du Service Client (lecture)",
        description="Réservé à l'administrateur général.",
        tags=["paiement"],
        responses={200: OpenApiTypes.OBJECT},
    ),
    patch=extend_schema(
        summary="Numéros de paiement du Service Client (modification)",
        description=(
            "Réservé à l'administrateur général. Champs facultatifs : "
            "`numero_depot_orange`, `numero_depot_mtn` (9 chiffres commençant "
            "par 6, indicatif 237 toléré) et `nom_affiche_depot`."
        ),
        tags=["paiement"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
    ),
)
class AdminParametresPaiementView(APIView):
    """
    GET/PATCH /api/admin-general/parametres-paiement/
    Numéros Orange Money et MTN MoMo du Service Client et nom affiché lors
    de l'opération, consommés par l'écran de paiement manuel.
    """

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _refus(request):
        profile = getattr(request.user, "profile", None)
        if profile is None or profile.user_type != "admin":
            return Response({"detail": "Accès réservé à l'administrateur général."}, status=403)
        return None

    @staticmethod
    def _etat():
        etat = {cle: ParametreSysteme.get(cle, default="") for cle in CLES_PAIEMENT_SERVICE_CLIENT}
        etat["ussd_orange_money"] = ussd_orange_money()
        etat["ussd_mtn_momo"] = USSD_MTN_MOMO
        return etat

    def get(self, request):
        return self._refus(request) or Response(self._etat())

    def patch(self, request):
        refus = self._refus(request)
        if refus:
            return refus
        valeurs, erreurs = {}, {}
        for cle in ("numero_depot_orange", "numero_depot_mtn"):
            if cle in request.data:
                brut = str(request.data.get(cle) or "").strip()
                numero = _numero_camerounais(brut) if brut else ""
                if numero is None:
                    erreurs[cle] = "Numéro invalide : 9 chiffres commençant par 6 (ex. 690000000)."
                else:
                    valeurs[cle] = numero
        if "nom_affiche_depot" in request.data:
            nom = " ".join(str(request.data.get("nom_affiche_depot") or "").split())
            if len(nom) > 80:
                erreurs["nom_affiche_depot"] = "80 caractères au plus."
            else:
                valeurs["nom_affiche_depot"] = nom
        if erreurs:
            return Response(erreurs, status=400)
        for cle, valeur in valeurs.items():
            # `save()` (et non `update()`) : le signal vide le cache de lecture.
            parametre, _ = ParametreSysteme.objects.get_or_create(cle=cle, defaults={"type": "string"})
            parametre.valeur = valeur
            parametre.save()
        return Response(self._etat())


@extend_schema_view(
    get=extend_schema(
        summary="Paramètres publics de paiement manuel",
        description=(
            "Retourne les paramètres non sensibles nécessaires à l'écran de "
            "paiement manuel (USSD, numéros de dépôt, nom affiché, WhatsApp "
            "Service Client, délai de validation annoncé) — public : un "
            "apprenant doit pouvoir les consulter pour savoir comment payer, "
            "sans être forcément déjà authentifié à cet instant précis de "
            "son parcours."
        ),
        tags=["paiement"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[
            OpenApiExample(
                name="Paramètres publics",
                summary="Réponse 200",
                value={
                    "ussd_orange_money": "#150*1#",
                    "ussd_mtn_momo": "*126#",
                    "numero_depot_orange": "694000000",
                    "numero_depot_mtn": "670000000",
                    "nom_affiche_depot": "YEKI SARL",
                    "whatsapp_service_client": "237600000000",
                    "delai_validation_paiement_minutes": 60,
                    "mode_paiement": "manuel",
                },
                response_only=True,
                status_codes=["200"],
            ),
        ],
    ),
)
class ParametresPubliquesView(APIView):
    """
    GET /api/parametres/publics/
    Paramètres non sensibles nécessaires à l'écran de paiement manuel
    (USSD, numéros de dépôt, nom affiché, WhatsApp Service Client, délai
    de validation annoncé) — public (P9.2) : un apprenant doit pouvoir les
    consulter pour savoir comment payer, sans être forcément déjà
    authentifié à cet instant précis de son parcours.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        return Response(
            {
                "ussd_orange_money": ussd_orange_money(),
                "ussd_mtn_momo": USSD_MTN_MOMO,
                "numero_depot_orange": ParametreSysteme.get("numero_depot_orange", default=""),
                "numero_depot_mtn": ParametreSysteme.get("numero_depot_mtn", default=""),
                "nom_affiche_depot": ParametreSysteme.get("nom_affiche_depot", default=""),
                "whatsapp_service_client": ParametreSysteme.get(
                    "whatsapp_service_client", default=""
                ),
                "delai_validation_paiement_minutes": int(
                    ParametreSysteme.get("delai_validation_paiement_minutes", default=60)
                ),
                # P9.3 : gouverne si CinetPay reste proposé à côté du paiement
                # manuel côté frontend — "manuel" | "cinetpay" | "les_deux".
                "mode_paiement": ParametreSysteme.get("mode_paiement", default="manuel"),
            }
        )


def telecharger_android(request):
    """Lien « Télécharger l'APK » du site : compte le téléchargement puis
    redirige vers le fichier de la dernière version publiée."""
    version = _derniere_version("android")
    apk_url = (version.download_url if version else "") or static(APK_PAR_DEFAUT)
    frequentation.enregistrer(request, "android")
    return redirect(apk_url)


class VisiteWebView(APIView):
    """POST /api/frequentation/web/ : ouverture de Yéki Web (une fois par session)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(tags=["core"], summary="Compter une visite de Yéki Web", request=None, responses={204: None})
    def post(self, request):
        frequentation.enregistrer(request, "web")
        return Response(status=204)
