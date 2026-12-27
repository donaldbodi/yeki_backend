"""
Lieu unique de calcul pour tout ce qui touche à la notation d'exercices et
au classement (P6.1). Remplace :

- `_enregistrer_evaluation_finale` (auparavant dupliquée dans
  `apps/evaluation/views/exercices.py`) — note officielle d'UN exercice.
- `RankingService` (auparavant `apps/evaluation/views/classement.py`,
  un stub non fonctionnel — `obtenir_classement_departement` et consorts
  n'existaient pas sur la classe) — score de classement à travers
  PLUSIEURS exercices.
- Les `Avg(EvaluationExercice.score)` de
  `apps/accounts/views/dashboards.py` et
  `apps/formation/views/dashboards.py`.

Règle métier actée (P6.1, aucune ambiguïté) : la note officielle d'un
exercice, ce sont les points de la DERNIÈRE tentative comprise dans le
nombre normal de tentatives (`Exercice.tentatives_max`) — jamais une
moyenne, jamais un maximum.

Le classement à travers plusieurs exercices reste une SOMME (pas une
moyenne, décision P6.1 inchangée) mais est désormais PONDÉRÉE par étoile
d'exercice (P6.3, décision qui REMPLACE explicitement le choix P6.1 de
« pas de pondération » — le commanditaire est revenu dessus : « il faut
faire une différence entre les exercices de 5,4,3,2,1 étoiles »). Poids
lus depuis `ParametreClassement` (jamais en dur), progression
volontairement NON LINÉAIRE (un 5★ vaut bien plus que 5× un 1★).

Les devoirs corrigés comptent aussi (v1.1.18) : note × coefficient du
devoir. Seuls les points de la période de classement en cours comptent :
ceux d'avant sont archivés par `Departement.reinitialiser_periode`.
"""

from django.contrib.auth.models import User
from django.db.models import Sum

from apps.evaluation.models import (
    EvaluationExercice,
    ParametreClassement,
    RangApprenant,
    ScoreDetail,
)
from apps.formation.models import Departement


class ClassementService:
    """Unique lieu de calcul des notes d'exercice et du classement."""

    @staticmethod
    def enregistrer_evaluation_finale(user, exercice, tentative):
        """
        Met à jour (ou crée) l'`EvaluationExercice` "officielle" de
        l'utilisateur pour cet exercice : elle reflète TOUJOURS les points
        de la tentative fournie — jamais une moyenne, jamais un maximum.
        `tentative` est déjà garantie être la dernière tentative autorisée
        par l'appelant (la création de nouvelles tentatives est plafonnée
        par `exercice.tentatives_max` avant d'atteindre ce point).

        Ne recopie plus le détail par question dans `ReponseExercice`
        (P6.2, décision actée) — ce modèle est devenu redondant depuis que
        `tentative.reponses` porte lui-même le snapshot complet et
        auto-suffisant de la tentative (voir
        `apps/evaluation/views/exercices.py::_corriger_reponses_exercice`).
        `ReponseExercice` n'est plus alimenté ; modèle et table conservés
        (règle « ne rien perdre »).
        """
        evaluation, _created = EvaluationExercice.objects.update_or_create(
            user=user,
            exercice=exercice,
            defaults={
                "score": tentative.score,
                "total": tentative.total_points,
                "tentative_finale": tentative,
            },
        )
        return evaluation

    @staticmethod
    def poids_par_etoile() -> dict:
        """
        Poids de classement par étoile d'exercice (1 à 5), lus depuis
        `ParametreClassement` — jamais en dur (P6.3, exigence explicite :
        modifiables sans redéploiement). Repli à 1.0 si une valeur n'a
        pas encore été semée (ne devrait pas arriver après migration,
        évite un crash plutôt qu'une KeyError sur une base incomplète).
        """
        poids_bruts = dict(
            ParametreClassement.objects.filter(
                source__in=["etoile_1", "etoile_2", "etoile_3", "etoile_4", "etoile_5"]
            ).values_list("source", "poids")
        )
        return {etoiles: poids_bruts.get(f"etoile_{etoiles}", 1.0) for etoiles in range(1, 6)}

    @staticmethod
    def _debut_periode(departement: Departement):
        """Début de la période de classement en cours : les points d'avant
        sont archivés (`Departement.reinitialiser_periode`) et ne comptent plus."""
        return getattr(departement, "date_debut_periode", None)

    @classmethod
    def points_par_apprenant(cls, departement: Departement, apprenant=None, poids_par_etoile=None) -> dict:
        """
        Points de classement de la période en cours, par apprenant :
        `{user_id: {"exercices": x, "notes_devoirs": y, "recents": z}}`.

        - Exercices : points de la dernière évaluation × poids de l'étoile
          (P6.3).
        - Devoirs corrigés du département : note × coefficient du devoir
          (le coefficient, choisi par l'enseignant, ne descend jamais sous
          le poids d'un exercice 3 étoiles — P17.14). Un devoir d'olympiade
          (sans cours) n'entre pas ici.
        - `recents` : part gagnée ces 7 derniers jours (progression).
        """
        from datetime import timedelta

        from django.db.models import Q
        from django.utils import timezone

        from apps.evaluation.models import SoumissionDevoir

        if poids_par_etoile is None:
            poids_par_etoile = cls.poids_par_etoile()
        debut = cls._debut_periode(departement)
        il_y_a_7_jours = timezone.now() - timedelta(days=7)

        evaluations = EvaluationExercice.objects.filter(exercice__cours__departement=departement)
        soumissions = SoumissionDevoir.objects.filter(
            devoir__cours_lie__departement=departement, statut="corrige", note__isnull=False
        )
        if apprenant is not None:
            evaluations = evaluations.filter(user=apprenant)
            soumissions = soumissions.filter(utilisateur=apprenant)
        if debut is not None:
            evaluations = evaluations.filter(
                Q(tentative_finale__date_tentative__gte=debut) | Q(tentative_finale__isnull=True, date__gte=debut)
            )
            soumissions = soumissions.filter(Q(corrige_le__gte=debut) | Q(corrige_le__isnull=True, soumis_le__gte=debut))

        points = {}

        def ligne(user_id):
            return points.setdefault(user_id, {"exercices": 0.0, "notes_devoirs": 0.0, "recents": 0.0})

        for user_id, score, etoiles, date_tentative, date_eval in evaluations.values_list(
            "user_id", "score", "exercice__etoiles", "tentative_finale__date_tentative", "date"
        ):
            valeur = (score or 0) * poids_par_etoile.get(etoiles, 1.0)
            ligne(user_id)["exercices"] += valeur
            if (date_tentative or date_eval) and (date_tentative or date_eval) >= il_y_a_7_jours:
                ligne(user_id)["recents"] += valeur

        for user_id, note, coefficient, corrige_le in soumissions.values_list(
            "utilisateur_id", "note", "devoir__coefficient", "corrige_le"
        ):
            valeur = (note or 0) * (coefficient or 1.0)
            ligne(user_id)["notes_devoirs"] += valeur
            if corrige_le and corrige_le >= il_y_a_7_jours:
                ligne(user_id)["recents"] += valeur
        return points

    @staticmethod
    def _progression(total: float, recents: float) -> float:
        """Part du score gagnée en 7 jours, en % du score d'il y a 7 jours (0 à 100)."""
        if recents <= 0:
            return 0.0
        avant = total - recents
        if avant <= 0:
            return 100.0
        return round(min(100.0, recents / avant * 100), 1)

    @classmethod
    def score_departement(cls, apprenant, departement: Departement, poids_par_etoile=None) -> float:
        """
        Score de classement d'un apprenant dans un département pour la
        période en cours : somme PONDÉRÉE des exercices (score × poids de
        l'étoile, P6.3) + des devoirs corrigés (note × coefficient) — pas
        de moyenne, pas de pourcentage. `apprenant` : `User` ou id.
        """
        p = cls.points_par_apprenant(departement, apprenant, poids_par_etoile)
        apprenant_id = getattr(apprenant, "id", apprenant)
        detail = p.get(apprenant_id, {})
        return detail.get("exercices", 0.0) + detail.get("notes_devoirs", 0.0)

    @staticmethod
    def score_total_exercices_enseignant(enseignant, departements=None) -> float:
        """
        Somme brute des points de toutes les évaluations d'exercices des
        cours de cet enseignant — remplace les anciens
        `Avg(EvaluationExercice.score)` des dashboards (accounts/formation).
        `departements` restreint optionnellement aux cours de ces
        départements (dashboard cadre de département).
        """
        qs = EvaluationExercice.objects.filter(exercice__cours__enseignant_principal=enseignant)
        if departements is not None:
            qs = qs.filter(exercice__cours__departement__in=departements)
        return qs.aggregate(total=Sum("score"))["total"] or 0.0

    @classmethod
    def calculer_classement_departement(cls, departement: Departement, limit=None) -> list[dict]:
        """
        Classe, par score décroissant, tous les apprenants ayant des points
        (exercices ou devoirs corrigés) dans ce département sur la période
        en cours. Chaque ligne porte le détail par catégorie et la
        progression sur 7 jours.
        """
        points = cls.points_par_apprenant(departement)
        utilisateurs = {
            u["id"]: u
            for u in User.objects.filter(id__in=points.keys()).values("id", "first_name", "last_name", "username")
        }

        resultats = []
        for apprenant_id, detail in points.items():
            u = utilisateurs.get(apprenant_id, {})
            nom = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("username", "")
            score = detail["exercices"] + detail["notes_devoirs"]
            resultats.append(
                {
                    "apprenant_id": apprenant_id,
                    "nom": nom,
                    "username": u.get("username", ""),
                    "score": round(score, 2),
                    "progression": cls._progression(score, detail["recents"]),
                    "detail": {
                        "exercices": round(detail["exercices"], 2),
                        "notes_devoirs": round(detail["notes_devoirs"], 2),
                    },
                }
            )

        # Égalité de score : ordre alphabétique (stable d'un appel à l'autre).
        resultats.sort(key=lambda r: (-r["score"], r["nom"].lower(), r["apprenant_id"]))
        for position, r in enumerate(resultats, start=1):
            r["rang"] = position

        if limit is not None:
            resultats = resultats[:limit]
        return resultats

    @classmethod
    def mettre_a_jour_rangs_departement(cls, departement: Departement) -> int:
        """Recalcule et persiste le classement d'un département dans
        `RangApprenant` (score, rang, progression) + `ScoreDetail`
        (« exercices », « notes_devoirs »). Un apprenant sans point sur la
        période en cours n'a plus de rang (son ancien rang est archivé)."""
        classement = cls.calculer_classement_departement(departement)
        classes = []
        for entree in classement:
            rang_apprenant, _created = RangApprenant.objects.update_or_create(
                apprenant_id=entree["apprenant_id"],
                departement=departement,
                defaults={"score": entree["score"], "rang": entree["rang"], "progression_semaine": entree["progression"]},
            )
            classes.append(entree["apprenant_id"])
            for categorie, score in entree["detail"].items():
                ScoreDetail.objects.update_or_create(
                    rang_apprenant=rang_apprenant,
                    categorie=categorie,
                    defaults={"score": score},
                )
        RangApprenant.objects.filter(departement=departement).exclude(apprenant_id__in=classes).delete()
        return len(classement)

    @classmethod
    def mettre_a_jour_tous_les_rangs(cls) -> int:
        total = 0
        for departement in Departement.objects.all():
            total += cls.mettre_a_jour_rangs_departement(departement)
        return total

    @classmethod
    def recalculer_et_detecter_gain(cls, user, departement: Departement) -> dict | None:
        """
        Recalcule le classement du département (P6.3, appelé après
        chaque soumission d'exercice) et détecte si LE RANG de `user`
        s'est amélioré (un nombre plus petit) par rapport à sa valeur
        juste avant ce recalcul. Retourne
        `{"rang_gagne": True, "ancien_rang", "nouveau_rang"}` si
        amélioré, sinon `None` (pas de changement, ça empire, ou premier
        calcul — pas d'« ancien rang » à comparer).

        Recalcule TOUT le département à chaque appel (comme
        `mettre_a_jour_rangs_departement`) — accepté comme compromis pour
        la taille actuelle de la plateforme, pas d'optimisation
        supplémentaire dans ce ticket.
        """
        rang_avant = RangApprenant.objects.filter(apprenant=user, departement=departement).first()
        ancien_rang = rang_avant.rang if rang_avant else None

        cls.mettre_a_jour_rangs_departement(departement)

        rang_apres = RangApprenant.objects.filter(apprenant=user, departement=departement).first()
        nouveau_rang = rang_apres.rang if rang_apres else None

        if ancien_rang is not None and nouveau_rang is not None and nouveau_rang < ancien_rang:
            return {
                "rang_gagne": True,
                "ancien_rang": ancien_rang,
                "nouveau_rang": nouveau_rang,
            }
        return None
