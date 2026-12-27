"""
Noms des niveaux de l'enseignement général francophone sans abréviation :
« 6ème » → « Sixième », « Seconde A (2nde A) » → « Seconde A »,
« Terminale C (Tle C) » → « Terminale C »… Le nom est aussi recopié partout
où il est stocké en texte (niveau des cours et des profils, niveaux
accessibles des départements et olympiades, niveaux ciblés), pour qu'aucun
cours ni apprenant ne perde son niveau. Licence 3 existe déjà (0007).
"""

import re

from django.db import migrations

COLLEGE = {"6ème": "Sixième", "5ème": "Cinquième", "4ème": "Quatrième", "3ème": "Troisième"}
PARENTHESE = re.compile(r"^((?:Seconde|Première|Terminale) [A-Z0-9]+) \((?:2nde|1ère|Tle) [A-Z0-9]+\)$")


def nouveau_nom(nom):
    nom = (nom or "").strip()
    if nom in COLLEGE:
        return COLLEGE[nom]
    m = PARENTHESE.match(nom)
    return m.group(1) if m else None


def _liste(texte, correspondance):
    if not texte:
        return texte
    morceaux = [m.strip() for m in texte.split(",")]
    return ",".join(correspondance.get(m, m) for m in morceaux if m)


def renommer(apps, correspondance):
    Niveau = apps.get_model("formation", "Niveau")
    Cours = apps.get_model("formation", "Cours")
    Departement = apps.get_model("formation", "Departement")
    Olympiade = apps.get_model("evaluation", "Olympiade")
    Profile = apps.get_model("accounts", "Profile")

    for ancien, nouveau in correspondance.items():
        niveau = Niveau.objects.filter(nom=ancien).first()
        if niveau is None:
            continue
        if Niveau.objects.filter(nom=nouveau).exists():
            niveau.delete()
        else:
            niveau.nom = nouveau
            niveau.save(update_fields=["nom"])
        Cours.objects.filter(niveau=ancien).update(niveau=nouveau)
        Profile.objects.filter(niveau=ancien).update(niveau=nouveau)

    for modele, champs in ((Departement, ("niveaux_accessibles", "niveaux_cibles")), (Olympiade, ("niveaux_accessibles",))):
        for objet in modele.objects.all().only("pk", *champs):
            modifies = []
            for champ in champs:
                avant = getattr(objet, champ)
                apres = _liste(avant, correspondance)
                if apres != avant:
                    setattr(objet, champ, apres)
                    modifies.append(champ)
            if modifies:
                objet.save(update_fields=modifies)


def correspondance_aller(apps):
    Niveau = apps.get_model("formation", "Niveau")
    return {n: nouveau_nom(n) for n in Niveau.objects.values_list("nom", flat=True) if nouveau_nom(n)}


def aller(apps, schema_editor):
    renommer(apps, correspondance_aller(apps))


def retour(apps, schema_editor):
    Niveau = apps.get_model("formation", "Niveau")
    inverse = {v: k for k, v in COLLEGE.items()}
    abreviations = {"Seconde": "2nde", "Première": "1ère", "Terminale": "Tle"}
    for nom in Niveau.objects.values_list("nom", flat=True):
        classe, _, serie = nom.partition(" ")
        if classe in abreviations and re.fullmatch(r"[A-Z0-9]+", serie or ""):
            inverse[nom] = f"{nom} ({abreviations[classe]} {serie})"
    renommer(apps, inverse)


class Migration(migrations.Migration):

    dependencies = [
        ("formation", "0014_sous_niveaux_et_favoris"),
        ("evaluation", "0016_reponse_photo_copie_corrigee"),
        ("accounts", "0007_comptes_lies"),
    ]

    operations = [migrations.RunPython(aller, retour)]
