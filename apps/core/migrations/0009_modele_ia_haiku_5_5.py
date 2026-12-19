"""
Yéki IA : le modèle enregistré en base (`claude-3-5-haiku-20241022`) est
retiré par Anthropic (toute requête échoue). Passage à la génération
actuelle de la gamme Haiku choisie : Claude Haiku 5.5. Un modèle déjà
changé à la main vers un autre nom (Sonnet, Opus…) n'est pas touché.
"""

from django.db import migrations

ANCIENS = ["claude-3-5-haiku-20241022", "claude-haiku-4-5-20251001", "claude-haiku-4-5"]
NOUVEAU = "claude-haiku-5-5"


def vers_haiku_5_5(apps, schema_editor):
    ParametreSysteme = apps.get_model("core", "ParametreSysteme")
    ParametreSysteme.objects.filter(cle="modele_ia", valeur__in=ANCIENS).update(valeur=NOUVEAU)


class Migration(migrations.Migration):
    dependencies = [("core", "0008_alter_historiqueactivite_action")]

    operations = [migrations.RunPython(vers_haiku_5_5, migrations.RunPython.noop)]
