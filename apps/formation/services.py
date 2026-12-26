
from apps.core.models import ParametreSysteme
from apps.formation.models import Lecon, Cours, Niveau, ProgressionLecon

# Valeur par défaut si `ParametreSysteme` ne contient pas encore la clé —
# mêmes 3 niveaux que l'ancien `choices=` figé sur `Departement.
# niveau_formation`, mais désormais modifiables sans redéploiement.
_NIVEAUX_FORMATION_PAR_DEFAUT = "debutant:Débutant,intermediaire:Intermédiaire,avance:Avancé"


def niveaux_formation_disponibles():
    """
    Niveaux de formation professionnelle (départements "formation métier")
    — liste fermée mais administrable sans redéploiement via
    `ParametreSysteme` (clé `niveaux_formation_disponibles`, format
    `code:Libellé,code:Libellé`) plutôt qu'un `choices=` figé sur le modèle
    (P11.6 — arbitrage : liste fermée mais administrable).
    """
    brut = ParametreSysteme.get("niveaux_formation_disponibles", _NIVEAUX_FORMATION_PAR_DEFAUT)
    resultat = []
    for paire in brut.split(","):
        if ":" not in paire:
            continue
        code, _, label = paire.partition(":")
        code = code.strip()
        if code:
            resultat.append({"code": code, "label": label.strip() or code})
    return resultat


def codes_niveaux_formation_disponibles():
    return [n["code"] for n in niveaux_formation_disponibles()]


def _trier_niveaux(noms):
    """Ordre de la table Niveau (6ème → Master 2) ; les autres à la fin, alphabétiques."""
    ordre = dict(Niveau.objects.values_list("nom", "ordre"))
    return sorted(set(noms), key=lambda n: (ordre.get(n, 10_000), n.lower()))


def niveaux_distincts(departement_id=None):
    """
    Niveaux distincts utilisés par au moins un cours — globaux, ou d'un
    département si `departement_id` est fourni (niveaux accessibles d'un
    département, choix du niveau à l'inscription), dans l'ordre de la table
    Niveau. Source commune à `DepartementNiveauxAPIView` (P5.4).
    """
    qs = Cours.objects.all()
    if departement_id is not None:
        qs = qs.filter(departement_id=departement_id)
    return _trier_niveaux(n for n in qs.values_list("niveau", flat=True).distinct() if n)


def niveaux_reference():
    """
    Liste de référence des niveaux (table Niveau, actifs), complétée des
    niveaux d'anciens cours qui n'y figurent pas — pour ne jamais faire
    disparaître un niveau déjà utilisé des filtres et formulaires.
    """
    actifs = list(Niveau.objects.filter(actif=True).values_list("nom", flat=True))
    anciens = Cours.objects.exclude(niveau__in=actifs).values_list("niveau", flat=True).distinct()
    return _trier_niveaux([*actifs, *(n for n in anciens if n)])


def _progression_cours(user, cours_qs):
    """Calcule le % de progression par cours pour cet apprenant."""
    progressions = ProgressionLecon.objects.filter(
        apprenant=user,
        cours__in=cours_qs,
    ).values("cours_id", "terminee")

    prog_map = {}
    for c in cours_qs:
        total = c.nb_lecons or Lecon.objects.filter(cours=c).count()
        if total == 0:
            prog_map[c.id] = 0.0
            continue
        terminees = sum(1 for p in progressions if p["cours_id"] == c.id and p["terminee"])
        prog_map[c.id] = round((terminees / total) * 100, 1)
    return prog_map


def _serialise_cours(c, prog_map):
    """Sérialise un Cours au format attendu par Flutter."""
    ep_nom = "—"
    if c.enseignant_principal:
        ep = c.enseignant_principal
        ep_nom = f"{ep.user.first_name} {ep.user.last_name}".strip() or ep.user.username
    dept = c.departement
    return {
        "id": c.id,
        "title": c.titre,
        "description": c.description_brief or "",
        "enseignant_principal": ep_nom,
        "lessons": c.nb_lecons,
        "assignments": c.nb_devoirs,
        "icon": c.icon_name or "school",
        "color": c.color_code or "#2884A0",
        "progression": prog_map.get(c.id, 0.0),
        # Infos département (= concours/formation)
        "departement_id": dept.id,
        "departement_nom": dept.nom,
        "parcours_nom": dept.parcours.nom if dept.parcours else "",
    }


def _serialise_departement_detail(dept, prog_map=None, include_cours=False, user=None, cours_qs=None):
    """Sérialise un Departement avec tous les champs enrichis selon son type."""
    from apps.accounts.services import _nom_profil

    cadre_data = None
    if dept.cadre:
        cadre_data = {
            "id": dept.cadre.id,
            "nom": _nom_profil(dept.cadre),
            "email": dept.cadre.user.email,
        }

    # `dept.image.url` délègue au storage backend réellement configuré
    # (FileSystemStorage en dev/test, Firebase Storage en production) —
    # une concaténation manuelle avec `MEDIA_URL` produirait une URL
    # cassée dès que le backend n'est plus le disque local (ex. GCS).
    image_url = dept.image.url if dept.image else None

    base = {
        "id": dept.id,
        "nom": dept.nom,
        "description": dept.description,
        "image_url": image_url,
        "couleur": dept.couleur,
        "prix": dept.prix,
        "prix_mensuel": dept.prix_mensuel,
        "prix_annuel": dept.prix_annuel,
        "prix_cycle": 0 if dept.cycle_est_annee else dept.prix_cycle,
        "prix_presentiel": dept.prix_presentiel,  # ✅ Ajout
        "type": dept.type_departement,
        "parcours_id": dept.parcours_id,
        "parcours_nom": dept.parcours.nom if dept.parcours else "",
        "parcours_type": dept.parcours.type_parcours if dept.parcours else "",
        "cadre": cadre_data,
        "created_at": dept.created_at.isoformat() if dept.created_at else None,
        "acces_restreint": dept.acces_restreint,
        "est_actif": dept.est_actif,
    }

    # Champs prépa concours
    if dept.est_prepa_concours:
        base.update(
            {
                "est_prepa_concours": True,
                "nom_concours": dept.nom_concours,
                "organisme_concours": dept.organisme_concours,
                "date_limite_inscription": (
                    dept.date_limite_inscription.isoformat()
                    if dept.date_limite_inscription
                    else None
                ),
                "date_examen": dept.date_examen.isoformat() if dept.date_examen else None,
                "arrete_ministeriel": dept.arrete_ministeriel,
                "niveaux_cibles": dept.niveaux_cibles,
                "places_disponibles": dept.places_disponibles,
                "debouches": dept.debouches,
            }
        )
    else:
        base["est_prepa_concours"] = False

    # Champs formation
    if dept.est_formation_metier or dept.est_formation_classique:
        base.update(
            {
                "est_formation_metier": dept.est_formation_metier,
                "est_formation_classique": dept.est_formation_classique,
                "duree_formation": dept.duree_formation,
                "mode": dept.mode,
                "certificat_delivre": dept.certificat_delivre,
                "prerequis": dept.prerequis,
                "objectifs": dept.objectifs,
                "domaine": dept.domaine,
                "ville": dept.ville,
                "est_certifiante": dept.est_certifiante,
            }
        )
    else:
        base["est_formation_metier"] = False
        base["est_formation_classique"] = False

    if include_cours:
        if cours_qs is None:
            cours_qs = Cours.objects.filter(departement=dept)
        cours_qs = cours_qs.select_related("enseignant_principal__user")
        pm = prog_map or (_progression_cours(user, cours_qs) if user else {})
        base["cours"] = [_serialise_cours(c, pm) for c in cours_qs]
        base["nb_cours"] = cours_qs.count()
        progs = [_serialise_cours(c, pm)["progression"] for c in cours_qs]
        base["progression_moyenne"] = round(sum(progs) / len(progs), 1) if progs else 0.0
    else:
        nb = Cours.objects.filter(departement=dept).count()
        base["nb_cours"] = nb

    return base


def cours_pour_apprenant(dept, profile):
    """
    Cours d'un département tels qu'un apprenant doit les voir, selon le
    contexte du département (jamais mélangé avec un autre département) :
    - formation métier : tous ses cours — leurs niveaux sont des niveaux
      professionnels (débutant, avancé…), pas le niveau scolaire ;
    - formation classique, prépa concours et cursus : UNIQUEMENT les cours
      du niveau de l'apprenant (plus de repli sur « tous les cours » : un
      apprenant de Seconde ne voit jamais les cours de Terminale).
    Sans niveau renseigné (anciens comptes), tous les cours.
    """
    qs = Cours.objects.filter(departement=dept)
    if dept.est_formation_metier and not dept.est_formation_classique:
        return qs
    niveau = ((profile.niveau if profile else "") or "").strip()
    if not niveau:
        return qs
    return qs.filter(niveau__iexact=niveau)


MESSAGE_AUTRE_NIVEAU = "Ce cours n'est pas proposé à votre niveau."


def cours_du_niveau_de(user, cours) -> bool:
    """
    Un apprenant ne voit que les cours de SON niveau (même règle que
    `cours_pour_apprenant`) : vrai pour les enseignants et administrateurs,
    pour les formations métier (niveaux professionnels), et pour un
    apprenant sans niveau renseigné.
    """
    if cours is None:
        return True
    profile = getattr(user, "profile", None)
    if profile is None or profile.user_type != "apprenant":
        return True
    dept = cours.departement
    if dept.est_formation_metier and not dept.est_formation_classique:
        return True
    niveau = (profile.niveau or "").strip().lower()
    return not niveau or (cours.niveau or "").strip().lower() == niveau
