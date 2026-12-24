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
Les apprenants d'un cours sont ceux de son département. Un élève compte une
seule fois par département, par parcours ou sur la plateforme, même s'il
suit plusieurs cours.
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
        possible = nb_lecons * nb_app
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
    depts = {d for _, d in lignes}
    if apprenants is None:
        apprenants = apprenants_par_departement(depts)
    if inscrits is None:
        inscrits = inscrits_par_departement(depts)

    def compte(qs, champ):
        return dict(qs.values(champ).annotate(n=Count("pk")).values_list(champ, "n"))

    lecons = compte(Lecon.objects.filter(cours_id__in=ids), "cours_id")
    exercices = compte(Exercice.objects.filter(cours_id__in=ids), "cours_id")
    devoirs = compte(Devoir.objects.filter(cours_lie_id__in=ids), "cours_lie_id")
    terminees = compte(ProgressionLecon.objects.filter(cours_id__in=ids, terminee=True), "cours_id")

    resultat = {}
    for pk, dept in lignes:
        nb_app = len(apprenants.get(dept, ()))
        nb_lecons = lecons.get(pk, 0)
        possible = nb_lecons * nb_app
        fait = terminees.get(pk, 0)
        resultat[pk] = {
            "departement_id": dept,
            "nb_apprenants": nb_app,
            "nb_inscrits": len(inscrits.get(dept, ())),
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
