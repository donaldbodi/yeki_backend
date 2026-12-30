
from django.db.models import Q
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
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "sous_niveau": c.sous_niveau or "",
        "niveau": c.niveau,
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

    base["sous_niveaux"] = sous_niveaux_de(dept)
    base["mon_sous_niveau"] = sous_niveau_choisi(user, dept) if base["sous_niveaux"] else None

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


# ── Sous-niveaux des formations ─────────────────────────────────────────

MESSAGE_SOUS_NIVEAU_REQUIS = "Choisissez d'abord votre sous-niveau dans cette formation."


def sous_niveaux_de(dept) -> list:
    """Sous-niveaux d'un département de formation (liste vide sinon)."""
    if not (dept.est_formation_metier or dept.est_formation_classique):
        return []
    return [s for s in (dept.sous_niveaux or []) if isinstance(s, str) and s.strip()]


def nettoyer_sous_niveaux(valeur) -> list:
    """Liste saisie par le coordonnateur : textes nettoyés, sans doublon."""
    if isinstance(valeur, str):
        valeur = [v for v in valeur.split("\n")]
    if not isinstance(valeur, (list, tuple)):
        return []
    vus, resultat = set(), []
    for brut in valeur:
        texte = " ".join(str(brut or "").split())[:120]
        if texte and texte.lower() not in vus:
            vus.add(texte.lower())
            resultat.append(texte)
    return resultat[:30]


def sous_niveau_choisi(user, dept):
    """Sous-niveau choisi par l'apprenant dans `dept` (None : pas encore)."""
    from apps.formation.models import ChoixSousNiveau

    if user is None or not getattr(user, "is_authenticated", False):
        return None
    choix = ChoixSousNiveau.objects.filter(apprenant=user, departement=dept).first()
    if choix is None:
        return None
    # Sous-niveau retiré depuis par le coordonnateur : choix à refaire.
    valides = {s.lower(): s for s in sous_niveaux_de(dept)}
    return valides.get(choix.sous_niveau.strip().lower())


def filtrer_par_sous_niveau(qs, dept, profile):
    """Apprenant d'une formation à sous-niveaux : les cours de son
    sous-niveau et les cours communs (sans sous-niveau) ; rien tant qu'il
    n'a pas choisi."""
    if not sous_niveaux_de(dept):
        return qs
    if profile is None or profile.user_type != "apprenant":
        return qs
    choix = sous_niveau_choisi(profile.user, dept)
    if choix is None:
        return qs.none()
    return qs.filter(Q(sous_niveau__iexact=choix) | Q(sous_niveau=""))


def cours_du_sous_niveau_de(user, cours) -> bool:
    """Apprenant (déjà vérifié par l'appelant) d'une formation à
    sous-niveaux : il doit avoir choisi le sien, et le cours doit en être
    (ou être commun)."""
    dept = cours.departement
    if not sous_niveaux_de(dept):
        return True
    choix = sous_niveau_choisi(user, dept)
    if choix is None:
        return False
    propre = (cours.sous_niveau or "").strip().lower()
    return not propre or propre == choix.lower()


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
    qs = filtrer_par_sous_niveau(Cours.objects.filter(departement=dept), dept, profile)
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
    if not cours_du_sous_niveau_de(user, cours):
        return False
    if dept.est_formation_metier and not dept.est_formation_classique:
        return True
    niveau = (profile.niveau or "").strip().lower()
    return not niveau or (cours.niveau or "").strip().lower() == niveau


MESSAGE_SOUS_NIVEAU_COURS = "Choisissez le sous-niveau du cours parmi ceux de la formation."


def valider_sous_niveau_cours(dept, valeur) -> str:
    """Sous-niveau d'un cours créé ou modifié : obligatoire (et pris dans la
    liste) quand la formation en a, toujours vide sinon."""
    from rest_framework import serializers

    liste = sous_niveaux_de(dept) if dept is not None else []
    if not liste:
        return ""
    texte = " ".join(str(valeur or "").split()).lower()
    correspondance = next((s for s in liste if s.lower() == texte), None)
    if correspondance is None:
        raise serializers.ValidationError({"sous_niveau": MESSAGE_SOUS_NIVEAU_COURS})
    return correspondance
