import logging

from django.db.models import Avg, Count, F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from datetime import timedelta

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from apps.accounts.models import Profile
from apps.core.schema_examples import ERREURS_COURANTES
from apps.evaluation.models import Devoir, SoumissionDevoir
from apps.evaluation.services import ClassementService
from apps.formation.statistiques import (
    apprenants_et_inscrits,
    apprenants_par_departement,
    inscrits_par_departement,
    stats_cours,
    stats_departements,
)
from apps.formation.models import Departement, Cours, Lecon, ProgressionLecon, DemandeAccesFormation

logger = logging.getLogger(__name__)


@extend_schema_view(
    get=extend_schema(
        summary="Dashboard de l'enseignant cadre",
        description=(
            "Retourne tous les départements gérés par l'enseignant cadre "
            "connecté, avec leurs cours, enseignants principaux et "
            "statistiques agrégées. Réservé aux profils de type "
            "'enseignant_cadre'. Réponse : `{nom, departements: [...], "
            "enseignants_principaux: [...], stats: {nb_departements, "
            "nb_cours, nb_apprenants, nb_enseignants, taux_moyen}}`."
        ),
        tags=["formation"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class EnseignantCadreDashboardView(APIView):
    """
    GET /api/enseignant/cadre/dashboard/

    Retourne tous les départements gérés par l'enseignant cadre,
    avec leurs cours, enseignants principaux et statistiques.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        if profile.user_type != "enseignant_cadre":
            return Response(
                {"detail": "Accès réservé aux enseignants cadres."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # ✅ Récupérer TOUS les départements du cadre
        departements = (
            Departement.objects.filter(cadre=profile, est_actif=True)
            .select_related("parcours")
            .prefetch_related("cours__enseignant_principal__user", "cours__enseignants__user")
        )

        nom_complet = (
            f"{profile.user.first_name} {profile.user.last_name}".strip() or profile.user.username
        )

        # Si aucun département, retourner une structure vide
        if not departements.exists():
            return Response(
                {
                    "nom": nom_complet,
                    "departements": [],
                    "stats": {
                        "nb_departements": 0,
                        "nb_cours": 0,
                        "nb_apprenants": 0,
                        "nb_inscrits": 0,
                        "nb_enseignants": 0,
                        "taux_moyen": 0,
                    },
                },
                status=status.HTTP_200_OK,
            )

        # ── Construire les données pour chaque département ──
        departements_data = []
        stats_globales = {
            "nb_departements": departements.count(),
            "nb_cours": 0,
            "nb_apprenants": 0,
            "nb_enseignants": 0,
            "taux_moyen": 0,
        }

        # Pour éviter les doublons d'enseignants
        enseignants_ids = set()
        total_taux = 0

        # Statistiques réelles (apps/formation/statistiques.py) : élèves
        # rattachés et abonnés, leçons, devoirs, complétion moyenne de TOUS
        # les élèves (et non celle du cadre connecté).
        ids_depts = [d.pk for d in departements]
        stats_dept = stats_departements(ids_depts)
        stats_c = stats_cours(Cours.objects.filter(departement_id__in=ids_depts))

        for dept in departements:
            # Récupérer les cours du département
            cours_qs = Cours.objects.filter(departement=dept).select_related(
                "enseignant_principal__user"
            )

            cours_data = []
            for c in cours_qs:
                ep_data = None
                if c.enseignant_principal:
                    ep = c.enseignant_principal
                    ep_data = {
                        "id": ep.id,
                        "nom": f"{ep.user.first_name} {ep.user.last_name}".strip()
                        or ep.user.username,
                        "username": ep.user.username,
                        "photo": request.build_absolute_uri(ep.avatar.url) if ep.avatar else None,
                    }
                    enseignants_ids.add(ep.id)

                s = stats_c[c.id]
                taux_completion = s["taux_moyen"]

                cours_data.append(
                    {
                        "id": c.id,
                        "titre": c.titre,
                        "niveau": c.niveau,
                        "nb_apprenants": s["nb_apprenants"],
                        "nb_inscrits": s["nb_inscrits"],
                        "taux_completion": taux_completion,
                        "color_code": c.color_code,
                        "icon_name": c.icon_name,
                        "enseignant_principal": ep_data,
                        "nb_lecons": s["nb_lecons"],
                        "nb_exercices": s["nb_exercices"],
                        "nb_devoirs": s["nb_devoirs"],
                    }
                )

                stats_globales["nb_cours"] += 1
                total_taux += taux_completion

            nb_apprenants = stats_dept[dept.pk]["nb_apprenants"]

            # Demandes d'accès en attente — même calcul que
            # `DepartementSerializer.get_demandes_acces`.
            demandes_acces = [
                {
                    "id": d.id,
                    "apprenant_id": d.apprenant.id,
                    "apprenant_nom": f"{d.apprenant.first_name} {d.apprenant.last_name}".strip()
                    or d.apprenant.username,
                    "apprenant_username": d.apprenant.username,
                    "message": d.message,
                    "cree_le": d.cree_le.isoformat(),
                }
                for d in DemandeAccesFormation.objects.filter(
                    departement=dept, statut="en_attente"
                ).select_related("apprenant")
            ]

            # Données du département
            dept_data = {
                "id": dept.id,
                "nom": dept.nom,
                "description": getattr(dept, "description", ""),
                "parcours": dept.parcours.nom if dept.parcours else "",
                "parcours_id": dept.parcours.id if dept.parcours else None,
                "couleur": dept.couleur,
                "prix": dept.prix,
                "est_actif": dept.est_actif,
                "type_departement": dept.type_departement,
                "image_url": request.build_absolute_uri(dept.image.url) if dept.image else None,
                # Champs spécifiques
                "est_prepa_concours": dept.est_prepa_concours,
                "nom_concours": dept.nom_concours,
                "organisme_concours": dept.organisme_concours,
                "date_limite_inscription": dept.date_limite_inscription,
                "date_examen": dept.date_examen,
                "arrete_ministeriel": dept.arrete_ministeriel,
                "places_disponibles": dept.places_disponibles,
                "debouches": dept.debouches,
                "est_formation_metier": dept.est_formation_metier,
                "est_formation_classique": dept.est_formation_classique,
                "duree_formation": dept.duree_formation,
                "mode": dept.mode,
                "certificat_delivre": dept.certificat_delivre,
                "prerequis": dept.prerequis,
                "objectifs": dept.objectifs,
                "ville": dept.ville,
                "domaine": dept.domaine,
                "est_certifiante": dept.est_certifiante,
                "niveau_formation": dept.niveau_formation,
                # Bug corrigé (modification par un cadre) : ces champs
                # étaient absents de ce dict — `departement_form_sheet.dart`
                # les initialisait alors à des valeurs par défaut et les
                # renvoyait quand même à chaque sauvegarde, écrasant
                # silencieusement les vraies valeurs en base.
                "acces_restreint": dept.acces_restreint,
                "niveaux_accessibles": dept.get_niveaux_accessibles_list(),
                "periode": dept.periode,
                "prix_presentiel": dept.prix_presentiel,
                "prix_mensuel": dept.prix_mensuel,
                "prix_annuel": dept.prix_annuel,
                "prix_presentiel_mensuel": dept.prix_presentiel_mensuel,
                "prix_presentiel_annuel": dept.prix_presentiel_annuel,
                "prix_cycle": dept.prix_cycle,
                "prix_presentiel_cycle": dept.prix_presentiel_cycle,
                "demandes_acces": demandes_acces,
                # Statistiques
                "nb_cours": cours_qs.count(),
                "nb_apprenants": nb_apprenants,
                "nb_inscrits": stats_dept[dept.pk]["nb_inscrits"],
                "nb_lecons": stats_dept[dept.pk]["nb_lecons"],
                "nb_exercices": stats_dept[dept.pk]["nb_exercices"],
                "nb_devoirs": stats_dept[dept.pk]["nb_devoirs"],
                "taux_moyen": stats_dept[dept.pk]["taux_moyen"],
                "cours": cours_data,
            }
            departements_data.append(dept_data)

        # ── Enseignants principaux distincts ──
        enseignants_data = []
        for ep_id in enseignants_ids:
            try:
                ep = Profile.objects.get(id=ep_id)
                nb_cours_ep = Cours.objects.filter(
                    enseignant_principal=ep, departement__in=departements
                ).count()
                # Élèves distincts des départements où il enseigne.
                nb_app_ep = apprenants_et_inscrits(
                    set(
                        Cours.objects.filter(
                            enseignant_principal=ep, departement__in=departements
                        ).values_list("departement_id", flat=True)
                    )
                )[0]

                # Somme brute des points d'exercices (pas de moyenne, P6.1).
                # Clé JSON `score_moyen` conservée telle quelle (ticket
                # backend seul, `cadre_dashboard_page.dart:1141` la
                # consomme) bien que le nom devienne trompeur — un
                # renommage exigerait une modification frontend coordonnée,
                # hors périmètre de ce ticket.
                score_moyen = round(
                    ClassementService.score_total_exercices_enseignant(
                        ep, departements=departements
                    ),
                    1,
                )

                enseignants_data.append(
                    {
                        "id": ep.id,
                        "nom": f"{ep.user.first_name} {ep.user.last_name}".strip()
                        or ep.user.username,
                        "username": ep.user.username,
                        "email": ep.user.email,
                        "photo": request.build_absolute_uri(ep.avatar.url) if ep.avatar else None,
                        "nb_cours": nb_cours_ep,
                        "nb_apprenants": nb_app_ep,
                        "score_moyen": score_moyen,
                    }
                )
            except Profile.DoesNotExist:
                pass

        # Calcul des moyennes globales — un élève rattaché à deux
        # départements du cadre compte une fois.
        stats_globales["nb_apprenants"], stats_globales["nb_inscrits"] = apprenants_et_inscrits(ids_depts)
        if stats_globales["nb_cours"] > 0:
            stats_globales["taux_moyen"] = round(total_taux / stats_globales["nb_cours"], 1)
        stats_globales["nb_enseignants"] = len(enseignants_data)

        return Response(
            {
                "nom": nom_complet,
                "departements": departements_data,
                "enseignants_principaux": enseignants_data,
                "stats": stats_globales,
            },
            status=status.HTTP_200_OK,
        )

    def _calculer_taux_completion_cours(self, cours, user):
        """Calcule le taux de complétion d'un cours pour un apprenant donné."""
        total_lecons = Lecon.objects.filter(cours=cours).count()
        if total_lecons == 0:
            return 0.0
        terminees = ProgressionLecon.objects.filter(
            apprenant=user, cours=cours, terminee=True
        ).count()
        return round((terminees / total_lecons) * 100, 1)

    def _calculer_taux_moyen_departement(self, cours_qs, user):
        """Calcule le taux de complétion moyen d'un département."""
        if not cours_qs.exists():
            return 0.0
        total = 0
        count = 0
        for cours in cours_qs:
            taux = self._calculer_taux_completion_cours(cours, user)
            total += taux
            count += 1
        return round(total / count, 1) if count > 0 else 0.0


@extend_schema_view(
    get=extend_schema(
        summary="Statistiques du dashboard de l'enseignant principal",
        description=(
            "Retourne les statistiques agrégées du dashboard de l'enseignant "
            "principal connecté : compteurs globaux, détail des devoirs par "
            "cours, liste des apprenants à risque (taux de rendu < 50%) et "
            "tendance des rendus sur 7 jours. Réservé aux profils de type "
            "'enseignant_principal'. Réponse : `{nom, stats: {nb_cours, "
            "nb_lecons, nb_devoirs, nb_apprenants, taux_rendu_global, "
            "moyenne_globale, nb_retards}, devoirs_par_cours: [...], "
            "apprenants_risque: [...], tendance_rendus: [...]}`."
        ),
        tags=["formation"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class PrincipalDashboardAPIView(APIView):
    """
    GET /api/principal/dashboard_stats/
    Retourne les statistiques du dashboard pour l'enseignant principal.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        if profile.user_type != "enseignant_principal":
            return Response({"detail": "Accès réservé aux enseignants principaux."}, status=403)

        # Récupérer les cours du principal — matérialisé en liste Python UNE
        # fois (évite que `cours_ids` (un queryset lazy) ne relance une
        # requête à chaque réutilisation plus bas, contrairement à
        # l'ancienne version).
        cours_qs = Cours.objects.filter(enseignant_principal=profile).select_related(
            "departement__parcours"
        )
        cours_list = list(cours_qs)
        cours_ids = [c.id for c in cours_list]

        # Si pas de cours, retourner des données vides
        if not cours_ids:
            return Response(
                {
                    "nom": f"{profile.user.first_name} {profile.user.last_name}".strip()
                    or profile.user.username,
                    "stats": {
                        "nb_cours": 0,
                        "nb_lecons": 0,
                        "nb_devoirs": 0,
                        "nb_apprenants": 0,
                        "nb_inscrits": 0,
                        "taux_rendu_global": 0,
                        "moyenne_globale": 0,
                        "nb_retards": 0,
                    },
                    "devoirs_par_cours": [],
                    "apprenants_risque": [],
                    "tendance_rendus": [],
                }
            )

        # Statistiques de base
        nb_cours = len(cours_ids)
        nb_lecons = Lecon.objects.filter(cours_id__in=cours_ids).count()
        nb_devoirs = Devoir.objects.filter(cours_lie_id__in=cours_ids).count()

        # Élèves des départements de ses cours (apps/formation/statistiques.py) :
        # rattachés pour le nombre d'apprenants ; abonnés (inscrits) pour les
        # devoirs, qui leur sont réservés.
        dept_par_cours = dict(Cours.objects.filter(pk__in=cours_ids).values_list("pk", "departement_id"))
        ids_depts = set(dept_par_cours.values())
        apprenants_par_dept = apprenants_par_departement(ids_depts)
        inscrits_par_dept = inscrits_par_departement(ids_depts)
        apprenants = len(set().union(*apprenants_par_dept.values())) if ids_depts else 0
        ids_inscrits = set().union(*inscrits_par_dept.values()) if ids_depts else set()
        apprenants_list = list(Profile.objects.filter(user_id__in=ids_inscrits).select_related("user"))
        nb_inscrits = len(apprenants_list)

        # Taux de rendu global / moyenne / retards — une seule requête
        # agrégée (3 `Count`/`Avg` conditionnels) au lieu de 3 requêtes
        # séparées.
        agg = SoumissionDevoir.objects.filter(devoir__cours_lie_id__in=cours_ids).aggregate(
            total_rendus=Count("id", filter=Q(statut__in=["soumis", "corrige", "en_retard"])),
            moyenne_globale=Avg("note", filter=Q(note__isnull=False)),
            retards=Count("id", filter=Q(soumis_le__gt=F("devoir__date_limite"))),
        )
        total_rendus = agg["total_rendus"] or 0
        moyenne_globale = agg["moyenne_globale"] or 0
        retards = agg["retards"] or 0
        total_attendu = nb_devoirs * nb_inscrits
        taux_rendu = min(100.0, total_rendus / total_attendu * 100) if total_attendu > 0 else 0

        # ── Apprenants à risque ──────────────────────────────────────
        # Root cause du dashboard qui ne charge plus : `Devoir` n'a PAS de
        # champ `cours` (seulement `cours_lie`, voir modèle) — l'ancienne
        # ligne `Devoir.objects.filter(cours__in=cours_ids)` levait un
        # `FieldError` dès qu'AU MOINS UN apprenant réel existait pour ce
        # principal (la boucle qui l'appelait ne s'exécutait jamais sur un
        # compte de démo sans apprenant inscrit — d'où "ça marchait avant,
        # ça casse maintenant que de vrais apprenants existent"). En plus
        # d'être fausse, cette requête était recalculée IDENTIQUE à chaque
        # itération (elle ne dépend d'aucune variable de la boucle) —
        # remplacée ici par `nb_devoirs`, déjà calculé une seule fois
        # ci-dessus (même valeur, un seul champ correctement nommé).
        #
        # Récupère TOUTES les soumissions pertinentes en UNE requête et les
        # agrège en Python par apprenant, plutôt qu'une requête par
        # apprenant (l'ancien `O(n)` en boucle).
        apprenants_risque = []
        if nb_devoirs > 0 and apprenants_list:
            soumissions_par_user: dict[int, list] = {}
            for s in SoumissionDevoir.objects.filter(
                devoir__cours_lie_id__in=cours_ids,
                utilisateur_id__in=[p.user_id for p in apprenants_list],
            ).values("utilisateur_id", "statut", "note"):
                soumissions_par_user.setdefault(s["utilisateur_id"], []).append(s)

            for p in apprenants_list:
                soums = soumissions_par_user.get(p.user_id, [])
                nb_rendus_p = sum(1 for s in soums if s["statut"] in ("soumis", "corrige", "en_retard"))
                taux = nb_rendus_p / nb_devoirs * 100
                if taux < 50:
                    notes = [s["note"] for s in soums if s["note"] is not None]
                    moyenne = (sum(notes) / len(notes)) if notes else 0
                    raison = "Taux de rendu faible" if taux < 30 else "Taux de rendu moyen"
                    apprenants_risque.append(
                        {
                            "id": p.id,
                            "nom": p.user.last_name or "",
                            "prenom": p.user.first_name or "",
                            "email": p.user.email or "",
                            "taux_rendu": round(taux, 1),
                            "moyenne": round(moyenne, 1),
                            "raison": raison,
                        }
                    )

        # ── Devoirs par cours ────────────────────────────────────────
        # Même principe : tous les devoirs et toutes les soumissions du
        # périmètre sont chargés en 2 requêtes puis regroupés en Python,
        # au lieu d'une requête par cours puis par devoir (l'ancien
        # `O(cours × devoirs)`). `apprenants_cours` (nb d'apprenants par
        # parcours) est lui aussi précalculé une seule fois par requête
        # groupée, plutôt que recompté à chaque itération de cours.
        devoirs_tous = list(
            Devoir.objects.filter(cours_lie_id__in=cours_ids).order_by("id")
        )
        devoirs_par_cours_id: dict[int, list] = {}
        for d in devoirs_tous:
            devoirs_par_cours_id.setdefault(d.cours_lie_id, []).append(d)

        soumissions_par_devoir_id: dict[int, list] = {}
        for s in SoumissionDevoir.objects.filter(
            devoir_id__in=[d.id for d in devoirs_tous]
        ).values("devoir_id", "statut", "soumis_le", "note"):
            soumissions_par_devoir_id.setdefault(s["devoir_id"], []).append(s)


        devoirs_par_cours = []
        for c in cours_list:
            try:
                devoirs = devoirs_par_cours_id.get(c.id, [])
                nb_devoirs_cours = len(devoirs)

                # Rendus attendus : élèves abonnés au département du cours.
                apprenants_cours = len(inscrits_par_dept.get(dept_par_cours.get(c.id), ()))

                total_rendus_cours = 0
                for d in devoirs:
                    total_rendus_cours += sum(
                        1
                        for s in soumissions_par_devoir_id.get(d.id, [])
                        if s["statut"] in ("soumis", "corrige", "en_retard")
                    )
                total_attendu_cours = nb_devoirs_cours * apprenants_cours
                taux_cours = (
                    min(100.0, total_rendus_cours / total_attendu_cours * 100)
                    if total_attendu_cours > 0
                    else 0
                )

                details_devoirs = []
                for devoir in devoirs:
                    try:
                        soums_devoir = soumissions_par_devoir_id.get(devoir.id, [])
                        rendus_devoir = [
                            s for s in soums_devoir if s["statut"] in ("soumis", "corrige", "en_retard")
                        ]

                        date_limite = devoir.date_limite.isoformat() if devoir.date_limite else None

                        nb_retards = 0
                        if devoir.date_limite:
                            nb_retards = sum(
                                1
                                for s in rendus_devoir
                                if s["soumis_le"] and s["soumis_le"] > devoir.date_limite
                            )

                        notes_devoir = [s["note"] for s in rendus_devoir if s["note"] is not None]
                        note_moyenne = (sum(notes_devoir) / len(notes_devoir)) if notes_devoir else 0

                        nb_rendus_devoir = len(rendus_devoir)
                        details_devoirs.append(
                            {
                                "id": devoir.id,
                                "titre": devoir.titre,
                                "date_limite": date_limite,
                                "nb_rendus": nb_rendus_devoir,
                                "nb_retards": nb_retards,
                                "taux_rendu": (
                                    round(min(100.0, nb_rendus_devoir / apprenants_cours * 100), 1)
                                    if apprenants_cours > 0
                                    else 0
                                ),
                                "note_moyenne": round(note_moyenne, 1) if note_moyenne else 0,
                                "type_correction": devoir.type_correction,
                            }
                        )
                    except Exception:
                        # Volontairement large : une ligne de devoir
                        # défectueuse ne doit pas faire tomber tout le
                        # dashboard, seulement être ignorée.
                        logger.exception(
                            "Erreur traitement devoir %s (dashboard principal)", devoir.id
                        )
                        continue

                devoirs_par_cours.append(
                    {
                        "cours_id": c.id,
                        "cours_titre": c.titre,
                        "nb_devoirs": nb_devoirs_cours,
                        "taux_rendu": round(taux_cours, 1),
                        "details_devoirs": details_devoirs,
                    }
                )
            except Exception:
                # Volontairement large (idem ci-dessus).
                logger.exception("Erreur traitement cours %s (dashboard principal)", c.id)
                continue

        # Tendance des rendus (7 derniers jours)
        # timezone.localtime() (pas timezone.now() directement) : .date() sur
        # un datetime aware sans conversion donne le jour calendaire en UTC,
        # pas en heure locale Douala (UTC+1) — une soumission entre 23h et
        # minuit heure locale serait comptée sur le mauvais jour.
        tendance_rendus = []
        for i in range(6, -1, -1):
            date = timezone.localtime(timezone.now()).date() - timedelta(days=i)
            nb_rendus_jour = SoumissionDevoir.objects.filter(
                devoir__cours_lie__in=cours_ids,  # NOTE: Vérifiez le nom du champ
                soumis_le__date=date,
                statut__in=["soumis", "corrige", "en_retard"],
            ).count()
            tendance_rendus.append({"date": date.isoformat(), "nb_rendus": nb_rendus_jour})

        return Response(
            {
                "nom": f"{profile.user.first_name} {profile.user.last_name}".strip()
                or profile.user.username,
                "stats": {
                    "nb_cours": nb_cours,
                    "nb_lecons": nb_lecons,
                    "nb_devoirs": nb_devoirs,
                    "nb_apprenants": apprenants,
                    "nb_inscrits": nb_inscrits,
                    "taux_rendu_global": round(taux_rendu, 1),
                    "moyenne_globale": round(moyenne_globale, 1) if moyenne_globale else 0,
                    "nb_retards": retards,
                },
                "devoirs_par_cours": devoirs_par_cours,
                "apprenants_risque": apprenants_risque,
                "tendance_rendus": tendance_rendus,
            }
        )


@extend_schema_view(
    get=extend_schema(
        summary="Lister les apprenants d'un cours avec leurs statistiques",
        description=(
            "Retourne la liste des apprenants d'un cours de l'enseignant "
            "principal connecté, avec taux de rendu, moyenne, dernier rendu "
            "et nombre de retards. Réservé aux profils de type "
            "'enseignant_principal'."
        ),
        tags=["formation"],
        parameters=[
            OpenApiParameter(
                "cours_id",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=True,
                description="Id du cours dont on veut la liste des apprenants.",
            ),
        ],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class PrincipalApprenantsCoursAPIView(APIView):
    """
    GET /api/principal/apprenants_cours/
    Query param: ?cours_id=123
    Retourne la liste des apprenants d'un cours avec leurs statistiques.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        if profile.user_type != "enseignant_principal":
            return Response({"detail": "Accès réservé aux enseignants principaux."}, status=403)

        cours_id = request.query_params.get("cours_id")
        if not cours_id:
            return Response({"detail": "cours_id requis."}, status=400)

        try:
            cours = Cours.objects.select_related("departement__parcours").get(
                id=cours_id, enseignant_principal=profile
            )
        except Cours.DoesNotExist:
            return Response({"detail": "Cours non trouvé ou non assigné."}, status=404)

        # Garde défensive (même que `PrincipalDashboardAPIView`) : en
        # pratique `Cours.departement`/`Departement.parcours` sont tous deux
        # des FK obligatoires (non nullables) — ce cas n'est donc pas
        # atteignable via le schéma actuel, confirmé en essayant de le
        # reproduire en test. Conservée par cohérence avec la vue sœur et
        # comme filet si le schéma venait à changer, sans coût réel.
        if not (cours.departement and cours.departement.parcours):
            return Response([])

        # Élèves rattachés au département du cours, avec leur statut
        # d'abonnement (apps/formation/statistiques.py).
        dept_id = cours.departement_id
        ids_apprenants = apprenants_par_departement([dept_id])[dept_id]
        ids_inscrits = inscrits_par_departement([dept_id])[dept_id]
        apprenants = list(Profile.objects.filter(user_id__in=ids_apprenants).select_related("user"))

        nb_devoirs_total = Devoir.objects.filter(cours_lie=cours).count()

        # Une seule requête pour toutes les soumissions du cours, agrégée en
        # Python par apprenant — au lieu d'une requête par apprenant.
        soumissions_par_user: dict[int, list] = {}
        for s in SoumissionDevoir.objects.filter(
            devoir__cours_lie=cours, utilisateur_id__in=[a.user_id for a in apprenants]
        ).values("utilisateur_id", "statut", "soumis_le", "note", "devoir__date_limite"):
            soumissions_par_user.setdefault(s["utilisateur_id"], []).append(s)

        result = []
        for apprenant in apprenants:
            soums = soumissions_par_user.get(apprenant.user_id, [])
            nb_rendus = sum(1 for s in soums if s["statut"] in ("soumis", "corrige", "en_retard"))
            taux_rendu = (nb_rendus / nb_devoirs_total * 100) if nb_devoirs_total > 0 else 0

            notes = [s["note"] for s in soums if s["note"] is not None]
            moyenne = (sum(notes) / len(notes)) if notes else 0

            rendus_dates = [s["soumis_le"] for s in soums if s["soumis_le"]]
            dernier_rendu = max(rendus_dates) if rendus_dates else None

            nb_retards = sum(
                1
                for s in soums
                if s["soumis_le"] and s["devoir__date_limite"] and s["soumis_le"] > s["devoir__date_limite"]
            )

            result.append(
                {
                    "id": apprenant.id,
                    "nom": f"{apprenant.user.first_name} {apprenant.user.last_name}".strip()
                    or apprenant.user.username,
                    "email": apprenant.user.email,
                    "inscrit": apprenant.user_id in ids_inscrits,
                    "taux_rendu": round(taux_rendu, 1),
                    "moyenne": round(moyenne, 1),
                    "dernier_rendu": dernier_rendu.isoformat() if dernier_rendu else None,
                    "nb_retards": nb_retards,
                }
            )

        return Response(result)


@extend_schema_view(
    get=extend_schema(
        summary="Détail des rendus pour un devoir ou un cours",
        description=(
            "Retourne les détails des soumissions de devoir pour un devoir "
            "précis (`devoir_id`) ou tous les devoirs d'un cours (`cours_id`), "
            "de l'enseignant principal connecté. L'un des deux paramètres est "
            "requis."
        ),
        tags=["formation"],
        parameters=[
            OpenApiParameter(
                "devoir_id",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=False,
                description="Id du devoir (alternative à cours_id).",
            ),
            OpenApiParameter(
                "cours_id",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=False,
                description="Id du cours (alternative à devoir_id).",
            ),
        ],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class PrincipalRendusDevoirsAPIView(APIView):
    """
    GET /api/principal/rendus_devoirs/
    Query param: ?devoir_id=123 (ou ?cours_id=123)
    Retourne les détails des rendus pour un devoir ou un cours.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        if profile.user_type != "enseignant_principal":
            return Response({"detail": "Accès réservé aux enseignants principaux."}, status=403)

        devoir_id = request.query_params.get("devoir_id")
        cours_id = request.query_params.get("cours_id")

        if not devoir_id and not cours_id:
            return Response({"detail": "devoir_id ou cours_id requis."}, status=400)

        soumissions = SoumissionDevoir.objects.all()

        if devoir_id:
            try:
                devoir = Devoir.objects.get(id=devoir_id, cours_lie__enseignant_principal=profile)
                soumissions = soumissions.filter(devoir=devoir)
            except Devoir.DoesNotExist:
                return Response({"detail": "Devoir non trouvé."}, status=404)
        elif cours_id:
            try:
                cours = Cours.objects.get(id=cours_id, enseignant_principal=profile)
                soumissions = soumissions.filter(devoir__cours_lie=cours)
            except Cours.DoesNotExist:
                return Response({"detail": "Cours non trouvé."}, status=404)

        result = []
        for s in soumissions.select_related("utilisateur", "devoir"):
            result.append(
                {
                    "id": s.id,
                    "apprenant": f"{s.utilisateur.first_name} {s.utilisateur.last_name}".strip()
                    or s.utilisateur.username,
                    "devoir": s.devoir.titre,
                    "date_rendu": s.soumis_le.isoformat() if s.soumis_le else None,
                    "note": s.note,
                    "est_en_retard": s.est_en_retard,
                    "statut": s.statut,
                }
            )

        return Response({"rendus": result, "total": len(result)})


@extend_schema_view(
    get=extend_schema(
        summary="Statistiques globales d'un enseignant administrateur",
        description=(
            "Retourne le nombre de départements, cours et leçons administrés "
            "par un enseignant_admin donné. Accessible uniquement à "
            "l'enseignant_admin concerné lui-même ou à l'administrateur "
            "général."
        ),
        tags=["formation"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class EnseignantAdminStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        admin_user = get_object_or_404(User, pk=pk, user_type="enseignant_admin")

        # ── Audit d'appartenance ──────────────────────────────────────
        # IsAuthenticated seul laissait n'importe quel utilisateur connecté
        # (même un apprenant) consulter les stats de n'importe quel
        # enseignant_admin en changeant `pk`. Seuls l'admin général et
        # l'enseignant_admin concerné lui-même y ont droit.
        profile = getattr(request.user, "profile", None)
        est_lui_meme = request.user.pk == admin_user.pk
        est_admin_general = bool(profile and profile.user_type == "admin")
        if not (est_lui_meme or est_admin_general):
            return Response(
                {"error": "Vous n'avez pas accès à ces statistiques."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # départements où le parcours est administré par admin_user
        departements_count = Departement.objects.filter(parcours__admin=admin_user).count()

        # cours et leçons reliés aux parcours adminés par admin_user
        cours_count = Cours.objects.filter(departement__parcours__admin=admin_user).count()
        lecons_count = Lecon.objects.filter(cours__departement__parcours__admin=admin_user).count()

        stats = {"departements": departements_count, "cours": cours_count, "lecons": lecons_count}
        return Response(stats, status=status.HTTP_200_OK)


@extend_schema(
    summary="Lister les cours de l'enseignant principal connecté",
    description=(
        "Retourne la liste complète (non paginée) des cours dont l'utilisateur "
        "connecté est enseignant principal, avec département et enseignants "
        "secondaires imbriqués. Réservé aux profils de type "
        "'enseignant_principal'."
    ),
    tags=["formation"],
    responses={200: OpenApiTypes.OBJECT},
    examples=[*ERREURS_COURANTES],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def enseignant_principal_cours(request):
    """
    GET /api/enseignant_principal/cours/
    Retourne la liste des cours de l'enseignant principal connecté.
    """
    try:
        profile = request.user.profile
    except Profile.DoesNotExist:
        return Response({"detail": "Profil introuvable."}, status=404)

    if profile.user_type != "enseignant_principal":
        return Response(
            {"detail": "Accès réservé aux enseignants principaux."},
            status=status.HTTP_403_FORBIDDEN,
        )

    cours = (
        Cours.objects.filter(enseignant_principal=profile)
        .select_related("departement", "enseignant_principal__user")
        .prefetch_related("enseignants__user")
    )

    stats = stats_cours(cours)
    data = []
    for c in cours:
        s = stats[c.id]
        enseignants_data = []
        for e in c.enseignants.all():
            enseignants_data.append(
                {
                    "id": e.id,
                    "username": e.user.username,
                    "email": e.user.email,
                    "user": {
                        "username": e.user.username,
                        "email": e.user.email,
                    },
                }
            )

        data.append(
            {
                "id": c.id,
                "titre": c.titre,
                "niveau": c.niveau,
                "description_brief": c.description_brief,
                "color_code": c.color_code,
                "icon_name": c.icon_name,
                "nb_lecons": s["nb_lecons"],
                "nb_devoirs": s["nb_devoirs"],
                "nb_exercices": s["nb_exercices"],
                "nb_apprenants": s["nb_apprenants"],
                "nb_inscrits": s["nb_inscrits"],
                "taux_completion": s["taux_moyen"],
                "departement": (
                    {
                        "id": c.departement.id,
                        "nom": c.departement.nom,
                    }
                    if c.departement
                    else None
                ),
                "enseignant_principal": (
                    {
                        "id": c.enseignant_principal.id,
                        "nom": f"{c.enseignant_principal.user.first_name} {c.enseignant_principal.user.last_name}".strip()
                        or c.enseignant_principal.user.username,
                        "username": c.enseignant_principal.user.username,
                    }
                    if c.enseignant_principal
                    else None
                ),
                "enseignants": enseignants_data,
            }
        )

    return Response(data, status=status.HTTP_200_OK)
