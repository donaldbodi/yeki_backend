"""
Séries de l'enseignement général francophone : Seconde, Première et
Terminale par série. « 1ère » et « Terminale », trop vagues, sont désactivés
(un cours qui les utilise encore garde son niveau). Les niveaux 6ème à 3ème
existent déjà sous ces noms : ils ne sont pas dupliqués.
"""

from django.db import migrations

SECONDES = ["A", "C", "D", "E", "TI", "SH", "AC"]
PREMIERES = ["A1", "A2", "A3", "A4", "A5", "ABI", "C", "D", "E", "TI", "SH", "AC"]
TERMINALES = ["A1", "A2", "A3", "A4", "A5", "ABI", "C", "D", "E", "TI", "AC"]
DESACTIVES = ["1ère", "Terminale"]


def ajouter(apps, schema_editor):
    Niveau = apps.get_model("formation", "Niveau")
    # Place libre après la 2nde (ordre 50) : la suite (technique, anglophone,
    # supérieur, à partir de 80) est décalée de 100.
    Niveau.objects.filter(ordre__gte=80).update(ordre=models_F("ordre") + 100)
    ordre = 51
    noms = (
        [(f"Seconde {s} (2nde {s})") for s in SECONDES]
        + [(f"Première {s} (1ère {s})") for s in PREMIERES]
        + [(f"Terminale {s} (Tle {s})") for s in TERMINALES]
    )
    for nom in noms:
        Niveau.objects.get_or_create(nom=nom, defaults={"section": "francophone_general", "ordre": ordre})
        ordre += 1
    Niveau.objects.filter(nom__in=DESACTIVES).update(actif=False)


def retirer(apps, schema_editor):
    Niveau = apps.get_model("formation", "Niveau")
    Niveau.objects.filter(nom__in=DESACTIVES).update(actif=True)


def models_F(champ):
    from django.db.models import F

    return F(champ)


class Migration(migrations.Migration):

    dependencies = [("formation", "0011_recompter_lecons_devoirs")]

    operations = [migrations.RunPython(ajouter, retirer)]
