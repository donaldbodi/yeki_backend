"""
Table Ecole : établissements secondaires et supérieurs du Cameroun pour le
champ « École » des apprenants. Remplie depuis `data/ecoles_cameroun.json`
(extrait OpenStreetMap du 27/12/2026, noms réels — © contributeurs
OpenStreetMap, ODbL — complété des universités d'État et grandes écoles,
voir `data/construire_ecoles.py`). L'administration peut en ajouter.
"""

import json
from pathlib import Path

from django.db import migrations, models

FICHIER = Path(__file__).resolve().parent.parent / "data" / "ecoles_cameroun.json"


def charger(apps, schema_editor):
    from apps.accounts.models import normaliser_recherche

    Ecole = apps.get_model("accounts", "Ecole")
    lignes = json.loads(FICHIER.read_text(encoding="utf-8"))
    vues = set()
    objets = []
    for e in lignes:
        cle = (e["nom"][:150], e["ville"][:80], e["categorie"])
        if cle in vues:
            continue
        vues.add(cle)
        objets.append(
            Ecole(
                nom=cle[0],
                categorie=e["categorie"],
                statut=e.get("statut", ""),
                ville=cle[1],
                departement=e.get("departement", "")[:80],
                region=e.get("region", "")[:80],
                source=e.get("source", "osm"),
                osm_id=e.get("osm", ""),
                recherche=normaliser_recherche(f"{e['nom']} {e['ville']} {e.get('departement', '')} {e.get('region', '')}"),
            )
        )
    Ecole.objects.bulk_create(objets, ignore_conflicts=True)


def vider(apps, schema_editor):
    apps.get_model("accounts", "Ecole").objects.filter(source__in=["osm", "officiel"]).delete()


class Migration(migrations.Migration):

    dependencies = [("accounts", "0007_comptes_lies")]

    operations = [
        migrations.CreateModel(
            name="Ecole",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nom", models.CharField(max_length=150)),
                (
                    "categorie",
                    models.CharField(
                        choices=[("secondaire", "Enseignement secondaire"), ("superieur", "Enseignement supérieur")],
                        db_index=True,
                        max_length=12,
                    ),
                ),
                (
                    "statut",
                    models.CharField(
                        blank=True, choices=[("public", "Public"), ("prive", "Privé"), ("", "Non précisé")], default="", max_length=10
                    ),
                ),
                ("ville", models.CharField(blank=True, default="", max_length=80)),
                ("departement", models.CharField(blank=True, default="", max_length=80)),
                ("region", models.CharField(blank=True, default="", max_length=80)),
                ("source", models.CharField(default="admin", help_text="osm, officiel ou admin", max_length=20)),
                ("osm_id", models.CharField(blank=True, default="", max_length=20)),
                ("recherche", models.CharField(blank=True, db_index=True, default="", editable=False, max_length=400)),
                ("actif", models.BooleanField(default=True)),
            ],
            options={"verbose_name": "École", "db_table": "yeki_ecole", "ordering": ["nom"]},
        ),
        migrations.AddConstraint(
            model_name="ecole",
            constraint=models.UniqueConstraint(fields=("nom", "ville", "categorie"), name="unique_ecole_nom_ville"),
        ),
        migrations.RunPython(charger, vider),
    ]
