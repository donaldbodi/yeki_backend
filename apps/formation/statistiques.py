"""
Statistiques réelles des départements et des cours, calculées en direct.

Les anciens compteurs stockés sur les cours (`Cours.nb_apprenants`,
`nb_lecons`, `nb_devoirs`) n'étaient pas tenus à jour (le premier ne l'était
jamais) : les pages des enseignants affichaient 0 apprenant alors qu'il y en
avait. Toutes les vues passent désormais par ce module.

Définitions (décision produit) :
- **apprenants** d'un département : élèves rattachés à ce département,
  gratuits compris — département choisi à l'inscription (`Profile.departement`)
  ou ajouté dans « Mon cursus » (`DepartementSuivi`, non masqué) ;
- **apprenants inscrits** : ceux qui ont un abonnement en cours à ce
  département (`AbonnementPremium` actif et non expiré).
Les apprenants d'un cours sont ceux de son département **qui suivent ce
cours**, c'est-à-dire, comme l'écran de l'apprenant les lui montre :
- dans un cursus, les élèves du **niveau exact** du cours (un élève de
  Terminale C ne compte que pour les cours de Terminale C, jamais pour ceux
  des autres Terminales) — un élève qui change de niveau est un autre compte,
  donc un autre élève ;
- dans une formation à sous-niveaux, les élèves du sous-niveau du cours (les
  cours communs, sans sous-niveau, comptent tous les élèves) ;
- ailleurs (prépa concours, formation sans sous-niveau), tous les élèves du
  département.
Un élève compte une seule fois par département, par parcours ou sur la
plateforme, même s'il suit plusieurs cours.
"""

from collections import defaultdict

from django.db.models import Count
from django.utils import timezone


def _ids(objets):
    return [getattr(o, "pk", o) for o in objets]


def apprenants_par_departement(departements) -> dict:
    """{departement_id: set(user_id)} des élèves rattachés."""
    from apps.accounts.models import Profile
    from apps.formation.models import DepartementSuivi

    ids = _ids(departements)
    resultat = {d: set() for d in ids}
    if not ids:
        return resultat
    rattaches = Profile.objects.filter(
        user_type="apprenant", user__is_active=True, departement_id__in=ids
    ).values_list("departement_id", "user_id")
    suivis = DepartementSuivi.objects.filter(
        departement_id__in=ids,
        masque=False,
        apprenant__is_active=True,
        apprenant__profile__user_type="apprenant",
    ).values_list("departement_id", "apprenant_id")
    for dept_id, user_id in list(rattaches) + list(suivis):
        resultat[dept_id].add(user_id)
    return resultat


def inscrits_par_departement(departements) -> dict:
    """{departement_id: set(user_id)} des élèves abonnés (abonnement en cours)."""
    from apps.paiement.models import AbonnementPremium

    ids = _ids(departements)
    resultat = {d: set() for d in ids}
    if not ids:
        return resultat
    abonnes = AbonnementPremium.objects.filter(
        departement_id__in=ids, actif=True, fin__gt=timezone.now(), utilisateur__is_active=True
    ).values_list("departement_id", "utilisateur_id")
    for dept_id, user_id in abonnes:
        resultat[dept_id].add(user_id)
    return resultat


def stats_departements(departements, stats_cours_sortie: dict | None = None) -> dict:
    """
    {departement_id: {nb_apprenants, nb_inscrits, nb_cours, nb_lecons,
    nb_exercices, nb_devoirs, taux_moyen}} pour une liste de départements, en
    quelques requêtes.
    """
    from apps.formation.models import Cours

    ids = _ids(departements)
    apprenants = apprenants_par_departement(ids)
    inscrits = inscrits_par_departement(ids)
    cours = stats_cours(Cours.objects.filter(departement_id__in=ids), apprenants=apprenants, inscrits=inscrits)
    if stats_cours_sortie is not None:
        stats_cours_sortie.update(cours)
    par_dept = defaultdict(list)
    for c in cours.values():
        par_dept[c["departement_id"]].append(c)
    resultat = {}
    for d in ids:
        liste = par_dept.get(d, [])
        nb_lecons = sum(c["nb_lecons"] for c in liste)
        nb_app = len(apprenants[d])
        terminees = sum(c["_lecons_terminees"] for c in liste)
        # Chaque élève ne peut terminer que les leçons des cours de son niveau.
        possible = sum(c["nb_lecons"] * c["nb_apprenants"] for c in liste)
        resultat[d] = {
            "nb_apprenants": nb_app,
            "nb_inscrits": len(inscrits[d]),
            "nb_cours": len(liste),
            "nb_lecons": nb_lecons,
            "nb_exercices": sum(c["nb_exercices"] for c in liste),
            "nb_devoirs": sum(c["nb_devoirs"] for c in liste),
            "taux_moyen": round(min(terminees, possible) / possible * 100, 1) if possible else 0.0,
        }
    return resultat


def _cle(texte) -> str:
    return " ".join(str(texte or "").split()).lower()


def apprenants_et_inscrits_par_cours(cours, apprenants=None, inscrits=None) -> tuple:
    """
    ({cours_id: set(user_id)} des apprenants, {cours_id: set(user_id)} des
    inscrits) — les élèves qui suivent réellement chaque cours (niveau exact
    dans un cursus, sous-niveau dans une formation ; voir l'en-tête).
    `apprenants`/`inscrits` : résultats déjà calculés par département.
    """
    from apps.accounts.models import Profile
    from apps.formation.models import ChoixSousNiveau, Cours

    ids = _ids(cours)
    if not ids:
        return {}, {}
    lignes = list(
        Cours.objects.filter(pk__in=ids).values_list(
            "pk",
            "departement_id",
            "niveau",
            "sous_niveau",
            "departement__parcours__type_parcours",
            "departement__est_formation_metier",
            "departement__est_formation_classique",
            "departement__sous_niveaux",
        )
    )
    depts = {ligne[1] for ligne in lignes}
    if apprenants is None:
        apprenants = apprenants_par_departement(depts)
    if inscrits is None:
        inscrits = inscrits_par_departement(depts)

    tous = set()
    for d in depts:
        tous |= apprenants.get(d, set()) | inscrits.get(d, set())
    niveaux = {u: _cle(n) for u, n in Profile.objects.filter(user_id__in=tous).values_list("user_id", "niveau")}
    choix = {
        (u, d): _cle(s)
        for u, d, s in ChoixSousNiveau.objects.filter(departement_id__in=depts, apprenant_id__in=tous).values_list(
            "apprenant_id", "departement_id", "sous_niveau"
        )
    }

    app_cours, ins_cours = {}, {}
    for pk, dept, niveau, sous_niveau, type_parcours, metier, classique, sous_niveaux in lignes:
        filtre = None
        if type_parcours == "cursus" and _cle(niveau):
            cible = _cle(niveau)

            def filtre(u, cible=cible):
                return niveaux.get(u) == cible

        elif (metier or classique) and _cle(sous_niveau) and any(
            isinstance(s, str) and s.strip() for s in (sous_niveaux or [])
        ):
            cible = _cle(sous_niveau)

            def filtre(u, cible=cible, dept=dept):
                return choix.get((u, dept)) == cible

        base_app = apprenants.get(dept, set())
        base_ins = inscrits.get(dept, set())
        app_cours[pk] = {u for u in base_app if filtre(u)} if filtre else set(base_app)
        ins_cours[pk] = {u for u in base_ins if filtre(u)} if filtre else set(base_ins)
    return app_cours, ins_cours


def apprenants_et_inscrits_cours(cours) -> tuple:
    """(nb apprenants distincts, nb inscrits distincts) qui suivent au moins
    un des cours donnés (enseignant principal, enseignant)."""
    app_cours, ins_cours = apprenants_et_inscrits_par_cours(cours)
    apprenants = set().union(*app_cours.values()) if app_cours else set()
    inscrits = set().union(*ins_cours.values()) if ins_cours else set()
    return len(apprenants), len(inscrits)


def stats_cours(cours, apprenants=None, inscrits=None) -> dict:
    """
    {cours_id: {departement_id, nb_apprenants, nb_inscrits, nb_lecons,
    nb_exercices, nb_devoirs, taux_moyen}} ; `cours` est une liste ou un
    queryset de cours.
    """
    from apps.evaluation.models import Devoir, Exercice
    from apps.formation.models import Cours, Lecon, ProgressionLecon

    if not hasattr(cours, "values_list"):
        cours = Cours.objects.filter(pk__in=_ids(cours))
    lignes = list(cours.values_list("pk", "departement_id"))
    ids = [pk for pk, _ in lignes]
    app_cours, ins_cours = apprenants_et_inscrits_par_cours(ids, apprenants=apprenants, inscrits=inscrits)

    def compte(qs, champ):
        return dict(qs.values(champ).annotate(n=Count("pk")).values_list(champ, "n"))

    lecons = compte(Lecon.objects.filter(cours_id__in=ids), "cours_id")
    exercices = compte(Exercice.objects.filter(cours_id__in=ids), "cours_id")
    devoirs = compte(Devoir.objects.filter(cours_lie_id__in=ids), "cours_lie_id")
    terminees = compte(ProgressionLecon.objects.filter(cours_id__in=ids, terminee=True), "cours_id")

    resultat = {}
    for pk, dept in lignes:
        nb_app = len(app_cours.get(pk, ()))
        nb_lecons = lecons.get(pk, 0)
        possible = nb_lecons * nb_app
        fait = terminees.get(pk, 0)
        resultat[pk] = {
            "departement_id": dept,
            "nb_apprenants": nb_app,
            "nb_inscrits": len(ins_cours.get(pk, ())),
            "nb_lecons": nb_lecons,
            "nb_exercices": exercices.get(pk, 0),
            "nb_devoirs": devoirs.get(pk, 0),
            "taux_moyen": round(min(fait, possible) / possible * 100, 1) if possible else 0.0,
            "_lecons_terminees": fait,
        }
    return resultat


def apprenants_et_inscrits(departements) -> tuple:
    """(nb apprenants distincts, nb inscrits distincts) sur un ensemble de
    départements : un élève rattaché à deux départements compte une fois."""
    apprenants = set().union(*apprenants_par_departement(departements).values()) if departements else set()
    inscrits = set().union(*inscrits_par_departement(departements).values()) if departements else set()
    return len(apprenants), len(inscrits)


def apprenants_et_inscrits_plateforme() -> tuple:
    """(élèves actifs sur Yéki, élèves ayant au moins un abonnement en cours)."""
    from apps.accounts.models import Profile
    from apps.paiement.models import AbonnementPremium

    nb = Profile.objects.filter(user_type="apprenant", user__is_active=True).count()
    abonnes = (
        AbonnementPremium.objects.filter(actif=True, fin__gt=timezone.now(), utilisateur__is_active=True)
        .values("utilisateur_id")
        .distinct()
        .count()
    )
    return nb, abonnes
