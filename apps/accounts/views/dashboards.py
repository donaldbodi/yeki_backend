from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from apps.accounts.models import Profile
from apps.accounts.services import _nom_profil
from apps.evaluation.services import ClassementService
from apps.formation.models import Parcours, Departement, Cours, Lecon
from apps.formation.serializers import ParcoursSerializer, DepartementSerializer, CoursSerializer
from apps.formation.views.certificats import infos_modele
from apps.core.frequentation import resume as resume_frequentation
from apps.formation.statistiques import (
    apprenants_et_inscrits,
    apprenants_et_inscrits_cours,
    apprenants_et_inscrits_plateforme,
    stats_cours,
    stats_departements,
)

from drf_spectacular.utils import extend_schema, extend_schema_view
from drf_spectacular.types import OpenApiTypes
from apps.core.schema_examples import ERREURS_COURANTES


@extend_schema_view(
    get=extend_schema(
        summary="Tableau de bord de l'administrateur général",
        description=(
            "Retourne le tableau de bord complet réservé au profil `admin` : "
            "statistiques globales (nb_parcours, nb_departements, nb_cours, "
            "nb_apprenants, nb_enseignants, nb_lecons), la liste des parcours "
            "et des départements avec leurs compteurs, le top 10 des "
            "enseignants par score moyen, et la liste complète des enseignants."
        ),
        tags=["accounts"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class AdminGeneralDashboardView(APIView):
    """
    GET /api/admin-general/dashboard/
    Dashboard complet pour l'administrateur général avec :
    - Stats globales
    - Liste des parcours
    - Liste des départements
    - Top enseignants
    - Liste complète des enseignants (avec filtres)
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        if profile.user_type != "admin":
            return Response({"detail": "Accès réservé à l'administrateur général."}, status=403)

        # Statistiques réelles, calculées une fois pour tous les départements
        # (voir apps/formation/statistiques.py).
        stats_dept = stats_departements(Departement.objects.values_list("pk", flat=True))

        # Parcours
        parcours_qs = Parcours.objects.prefetch_related("departements__cours", "admin__user").all()

        parcours_data = []
        for p in parcours_qs:
            depts = p.departements.all()
            nb_depts = len(depts)
            ids_depts = [d.pk for d in depts]
            nb_app, nb_inscrits = apprenants_et_inscrits(ids_depts)
            nb_cours = sum(stats_dept[d]["nb_cours"] for d in ids_depts)
            taux = [stats_dept[d]["taux_moyen"] for d in ids_depts if stats_dept[d]["nb_apprenants"]]

            admin_data = None
            if p.admin:
                admin_data = {
                    "id": p.admin.id,
                    "nom": _nom_profil(p.admin),
                    "username": p.admin.user.username,
                    "email": p.admin.user.email,
                    "user_type": p.admin.user_type,
                }

            parcours_data.append(
                {
                    "id": p.id,
                    "nom": p.nom,
                    "type_parcours": p.type_parcours,
                    "nb_departements": nb_depts,
                    "nb_apprenants": nb_app,
                    "nb_inscrits": nb_inscrits,
                    "nb_cours": nb_cours,
                    "taux_moyen": round(sum(taux) / len(taux), 1) if taux else 0.0,
                    "enseignant_admin": admin_data,
                }
            )

        # Départements
        departements_qs = (
            Departement.objects.select_related("parcours", "cadre__user")
            .prefetch_related("cours")
            .all()
        )

        depts_data = []
        for d in departements_qs:
            s = stats_dept[d.pk]
            nb_cours = s["nb_cours"]
            nb_app = s["nb_apprenants"]

            depts_data.append(
                {
                    "id": d.id,
                    "nom": d.nom,
                    "parcours": d.parcours.nom if d.parcours else "",
                    "parcours_id": d.parcours.id if d.parcours else None,
                    "nb_cours": nb_cours,
                    "nb_apprenants": nb_app,
                    "nb_inscrits": s["nb_inscrits"],
                    "taux_moyen": s["taux_moyen"],
                    "cadre": (
                        {
                            "id": d.cadre.id,
                            "nom": _nom_profil(d.cadre),
                        }
                        if d.cadre
                        else None
                    ),
                }
            )

        # Statistiques globales
        nb_apprenants_plateforme, nb_inscrits_plateforme = apprenants_et_inscrits_plateforme()
        stats = {
            "nb_parcours": Parcours.objects.count(),
            "nb_departements": Departement.objects.count(),
            "nb_cours": Cours.objects.count(),
            "nb_apprenants": nb_apprenants_plateforme,
            "nb_inscrits": nb_inscrits_plateforme,
            "nb_enseignants": Profile.objects.filter(
                user_type__in=[
                    "enseignant_admin",
                    "enseignant_cadre",
                    "enseignant_principal",
                    "enseignant",
                ]
            ).count(),
            "nb_lecons": Lecon.objects.count(),
        }
        # Fréquentation du site, de Yéki Web et téléchargements Android.
        stats["frequentation"] = resume_frequentation()

        # Somme brute des points d'exercices de leurs cours (pas de moyenne,
        # P6.1) — un enseignant avec plus d'exercices/apprenants a
        # mécaniquement un score plus élevé, choix assumé (voir
        # ClassementService). Un appel par enseignant candidat (pas de
        # requête agrégée unique possible avec ce calcul) : acceptable ici,
        # dashboard admin peu fréquenté, pas un chemin critique.
        top_enseignants = []
        candidats = Profile.objects.filter(user_type__in=["enseignant_principal", "enseignant"])
        classement_enseignants = sorted(
            (
                (e, ClassementService.score_total_exercices_enseignant(e))
                for e in candidats
            ),
            key=lambda item: item[1],
            reverse=True,
        )[:10]

        for e, score in classement_enseignants:
            if score:
                top_enseignants.append(
                    {
                        "id": e.id,
                        "nom": _nom_profil(e),
                        "role": e.user_type,
                        "score": round(score, 1),
                    }
                )

        # ✅ Liste complète des enseignants (tous types, triés par date de création)
        # `service_client` ajouté pour rester cohérent avec
        # AdminGeneralSearchEnseignantsView, qui l'inclut déjà — sans ça, un
        # compte service_client tout juste modifié pouvait redisparaître de
        # cette liste embarquée (course entre chargerDashboard() et
        # rechercherEnseignants(), lancés en parallèle par
        # AdminGeneralController.modifierEnseignant()).
        enseignants = (
            Profile.objects.filter(
                user_type__in=[
                    "enseignant",
                    "enseignant_principal",
                    "enseignant_cadre",
                    "enseignant_admin",
                    "service_client",
                ]
            )
            .select_related("user")
            .order_by("-user__date_joined")
        )

        enseignants_data = []
        for e in enseignants:
            enseignants_data.append(
                {
                    "id": e.id,
                    "username": e.user.username,
                    "email": e.user.email,
                    "nom": _nom_profil(e),
                    "user_type": e.user_type,
                    "is_active": e.is_active,
                    "date_joined": e.user.date_joined.isoformat(),
                    "bio": e.bio or "",
                    "phone": e.phone or "",
                    "avatar": request.build_absolute_uri(e.avatar.url) if e.avatar else None,
                }
            )

        nom_complet = _nom_profil(profile)

        return Response(
            {
                "nom": nom_complet,
                "stats": stats,
                "parcours": parcours_data,
                "departements": depts_data,
                "top_enseignants": top_enseignants,
                "enseignants": enseignants_data,
            },
            status=200,
        )


@extend_schema_view(
    get=extend_schema(
        summary="Tableau de bord de l'enseignant administrateur de parcours",
        description=(
            "Retourne le tableau de bord complet réservé au profil "
            "`enseignant_admin` : les départements de son parcours (avec "
            "cadres, cours, effectifs), les cadres associés, les olympiades en "
            "attente de validation (prix_global=0, devoir non publié) et des "
            "statistiques globales. Retourne une structure vide si aucun "
            "parcours n'est encore associé à cet enseignant."
        ),
        tags=["accounts"],
        responses={200: OpenApiTypes.OBJECT},
        examples=[*ERREURS_COURANTES],
    ),
)
class EnseignantAdminDashboardView(APIView):
    """
    GET /api/enseignant/admin/dashboard/

    Dashboard complet pour l'enseignant_admin incluant :
    - Départements du parcours
    - Cadres du parcours
    - Départements (sans validation)
    - Statistiques globales
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.profile
        except Profile.DoesNotExist:
            return Response({"detail": "Profil introuvable."}, status=404)

        if profile.user_type != "enseignant_admin":
            return Response(
                {"detail": "Accès réservé aux enseignants administrateurs."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # ── Récupérer le parcours de l'admin ────────────────────
        try:
            parcours_qs = Parcours.objects.prefetch_related(
                "departements__cours",
                "departements__cadre__user",
            ).get(admin=profile)
        except Parcours.DoesNotExist:
            return Response(
                {
                    "nom": _nom_profil(profile),
                    "stats": {},
                    "departements": [],
                    "cadres": [],
                    "nom_parcours": "",
                    "id_parcours": 0,
                    "type_parcours": "",
                }
            )

        # ── Départements ─────────────────────────────────────────
        departements_data = []
        cadres_dict = {}

        depts_parcours = list(parcours_qs.departements.all())
        stats_dept = stats_departements([d.pk for d in depts_parcours])
        apprenants_cadre = {}
        for dept in depts_parcours:
            s = stats_dept[dept.pk]
            nb_cours = s["nb_cours"]
            nb_app = s["nb_apprenants"]

            cadre_data = None
            if dept.cadre:
                cadre_data = {
                    "id": dept.cadre.id,
                    "nom": _nom_profil(dept.cadre),
                    "email": dept.cadre.user.email,
                }
                if dept.cadre.id not in cadres_dict:
                    cadres_dict[dept.cadre.id] = {
                        "id": dept.cadre.id,
                        "nom": cadre_data["nom"],
                        "username": dept.cadre.user.username,
                        "email": dept.cadre.user.email,
                        "nb_cours": 0,
                        "nb_apprenants": 0,
                    }
                # Un cadre peut tenir plusieurs départements : totaux cumulés.
                cadres_dict[dept.cadre.id]["nb_cours"] += nb_cours
                apprenants_cadre.setdefault(dept.cadre.id, []).append(dept.pk)

            dept_info = {
                "id": dept.id,
                "nom": dept.nom,
                "parcours": parcours_qs.nom,
                "parcours_id": parcours_qs.id,
                "type_dept": dept.type_departement,
                "description": dept.description,
                "nb_cours": nb_cours,
                "nb_apprenants": nb_app,
                "nb_inscrits": s["nb_inscrits"],
                "nb_lecons": s["nb_lecons"],
                "nb_exercices": s["nb_exercices"],
                "nb_devoirs": s["nb_devoirs"],
                "prix": dept.prix,
                "prix_presentiel": dept.prix_presentiel,
                "couleur": dept.couleur,
                "taux_moyen": s["taux_moyen"],
                "cadre": cadre_data,
                "est_actif": dept.est_actif,
                "acces_restreint": dept.acces_restreint,
                # Champs spécifiques au type
                "est_prepa_concours": dept.est_prepa_concours,
                "est_formation_metier": dept.est_formation_metier,
                "est_formation_classique": dept.est_formation_classique,
                "nom_concours": dept.nom_concours,
                "organisme_concours": dept.organisme_concours,
                "date_limite_inscription": dept.date_limite_inscription,
                "date_examen": dept.date_examen,
                "duree_formation": dept.duree_formation,
                "mode": dept.mode,
                "certificat_delivre": dept.certificat_delivre,
                "domaine": dept.domaine,
                "ville": dept.ville,
                "est_certifiante": dept.est_certifiante,
                # Modèle du certificat (formations certifiantes).
                **infos_modele(request, dept),
                # ✅ Ajout du niveau_formation
                "niveau_formation": (
                    dept.niveau_formation if hasattr(dept, "niveau_formation") else None
                ),
                # Bug corrigé (« les prix ne s'enregistrent pas ») : le
                # formulaire de modification (`departement_form_sheet.dart`)
                # est pré-rempli avec CE dictionnaire, puis renvoie tous ses
                # champs. Sans eux, il affichait 0 et réécrivait 0 en base à
                # chaque modification (prix, niveaux, cycles, champs prépa).
                "prix_mensuel": dept.prix_mensuel,
                "prix_annuel": dept.prix_annuel,
                "prix_presentiel_mensuel": dept.prix_presentiel_mensuel,
                "prix_presentiel_annuel": dept.prix_presentiel_annuel,
                "prix_cycle": dept.prix_cycle,
                "prix_presentiel_cycle": dept.prix_presentiel_cycle,
                "niveaux_accessibles": dept.get_niveaux_accessibles_list(),
                "sous_niveaux": list(dept.sous_niveaux or []),
                "periode": dept.periode,
                "cycle_date_debut": dept.cycle_date_debut,
                "cycle_duree_mois": dept.cycle_duree_mois,
                "cycle_nombre": dept.cycle_nombre,
                "cycle_placement": dept.cycle_placement,
                "libelle_abonnement_cycle": dept.libelle_abonnement_cycle(),
                "arrete_ministeriel": dept.arrete_ministeriel,
                "places_disponibles": dept.places_disponibles,
                "debouches": dept.debouches,
                "prerequis": dept.prerequis,
                "objectifs": dept.objectifs,
            }
            departements_data.append(dept_info)

        for cadre_id, ids in apprenants_cadre.items():
            cadres_dict[cadre_id]["nb_apprenants"] = apprenants_et_inscrits(ids)[0]

        # ── Stats globales ───────────────────────────────────────
        # Un élève rattaché à deux départements du parcours compte une fois.
        ids_parcours = [d.pk for d in depts_parcours]
        nb_app_parcours, nb_inscrits_parcours = apprenants_et_inscrits(ids_parcours)
        enseignants = set(cadres_dict)
        for c in Cours.objects.filter(departement_id__in=ids_parcours).prefetch_related("enseignants"):
            if c.enseignant_principal_id:
                enseignants.add(c.enseignant_principal_id)
            enseignants.update(e.pk for e in c.enseignants.all())
        stats = {
            "nb_departements": len(departements_data),
            "nb_cours": sum(d["nb_cours"] for d in departements_data),
            "nb_apprenants": nb_app_parcours,
            "nb_inscrits": nb_inscrits_parcours,
            "nb_enseignants": len(enseignants),
        }

        return Response(
            {
                "nom": _nom_profil(profile),
                "stats": stats,
                "nom_parcours": parcours_qs.nom,
                "id_parcours": parcours_qs.id,
                "type_parcours": parcours_qs.type_parcours,
                "departements": departements_data,
                "cadres": list(cadres_dict.values()),
            }
        )


@extend_schema(
    summary="Données de tableau de bord génériques selon le rôle",
    description=(
        "Retourne des données de tableau de bord adaptées au rôle de "
        "l'utilisateur connecté : toujours `role` et `nom` ; puis, selon le "
        "rôle, `parcours` (admin, enseignant_admin), `departements` "
        "(enseignant_cadre) ou `cours` (enseignant_principal, enseignant). "
        "Renvoie 403 pour les rôles non gérés ici (ex : apprenant)."
    ),
    tags=["accounts"],
    responses={200: OpenApiTypes.OBJECT},
    examples=[*ERREURS_COURANTES],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_dashboard_data(request):
    try:
        user = request.user
        profile = Profile.objects.get(user=user)
    except Profile.DoesNotExist:
        return Response({"error": "Profil introuvable"}, status=status.HTTP_404_NOT_FOUND)

    role = getattr(profile, "user_type", None)

    data = {
        "role": role,
        "nom": f"{profile.user.first_name} {profile.user.last_name}".strip()
        or profile.user.username,
    }

    # Pas de try/except Exception ici : une erreur inattendue (requête DB en
    # échec, etc.) doit remonter à EXCEPTION_HANDLER (apps/core/exceptions.py)
    # qui la journalise avec traceback + request_id et renvoie un SERVER_ERROR
    # propre, plutôt que de fuiter le message technique `str(e)` au client
    # comme le faisait l'ancien code.
    if role == "admin":
        parcours = Parcours.objects.select_related("admin").all()
        data["parcours"] = ParcoursSerializer(parcours, many=True).data

    elif role == "enseignant_admin":
        parcours = Parcours.objects.filter(admin=profile)
        data["parcours"] = ParcoursSerializer(parcours, many=True).data

    elif role == "enseignant_cadre":
        departements = Departement.objects.filter(cadre=profile)
        data["departements"] = DepartementSerializer(departements, many=True).data

    elif role == "enseignant_principal":
        cours = Cours.objects.filter(enseignant_principal=profile)
        data["cours"] = CoursSerializer(cours, many=True).data

    elif role == "enseignant":
        cours = profile.cours_secondaires.all()
        data["cours"] = CoursSerializer(cours, many=True).data
        # L'écran de l'enseignant lit ce bloc ; il n'était jamais renvoyé
        # (tous ses chiffres restaient à 0).
        stats_c = stats_cours(cours)
        nb_apprenants, nb_inscrits = apprenants_et_inscrits_cours(list(stats_c))
        data["stats"] = {
            "nb_cours": len(stats_c),
            "nb_apprenants": nb_apprenants,
            "nb_inscrits": nb_inscrits,
            "nb_lecons": sum(s["nb_lecons"] for s in stats_c.values()),
            "nb_exercices": sum(s["nb_exercices"] for s in stats_c.values()),
            "nb_devoirs": sum(s["nb_devoirs"] for s in stats_c.values()),
        }

    else:
        return Response({"error": "Rôle non géré ici."}, status=status.HTTP_403_FORBIDDEN)

    return Response(data, status=status.HTTP_200_OK)
