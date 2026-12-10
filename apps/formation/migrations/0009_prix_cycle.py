from django.db import migrations, models
from django.db.models import F


def copier_prix_du_cycle(apps, schema_editor):
    """
    Jusqu'ici `prix_annuel` / `prix_presentiel_annuel` étaient en réalité le
    prix d'un cycle (décision produit) : la valeur est copiée dans les
    nouveaux prix du cycle et conservée comme prix de l'année. Rien ne change
    pour les apprenants ; l'administrateur ajuste ensuite le prix de l'année
    si le cycle est plus court qu'un an.
    """
    Departement = apps.get_model("formation", "Departement")
    Departement.objects.update(
        prix_cycle=F("prix_annuel"), prix_presentiel_cycle=F("prix_presentiel_annuel")
    )


class Migration(migrations.Migration):
    dependencies = [
        ("formation", "0008_departementsuivi"),
    ]

    operations = [
        migrations.AddField(
            model_name="departement",
            name="prix_cycle",
            field=models.PositiveIntegerField(
                blank=True, default=0, help_text="Prix du forfait cycle, en ligne (FCFA)"
            ),
        ),
        migrations.AddField(
            model_name="departement",
            name="prix_presentiel_cycle",
            field=models.PositiveIntegerField(
                blank=True, default=0, help_text="Forfait présentiel par cycle, facultatif (FCFA)"
            ),
        ),
        migrations.AlterField(
            model_name="departement",
            name="prix_annuel",
            field=models.PositiveIntegerField(default=0, help_text="Prix du forfait année, en ligne (FCFA)"),
        ),
        migrations.AlterField(
            model_name="departement",
            name="prix_presentiel_mensuel",
            field=models.PositiveIntegerField(
                blank=True, default=0, help_text="Forfait présentiel par mois, facultatif (FCFA)"
            ),
        ),
        migrations.AlterField(
            model_name="departement",
            name="prix_presentiel_annuel",
            field=models.PositiveIntegerField(
                blank=True, default=0, help_text="Forfait présentiel par an, facultatif (FCFA)"
            ),
        ),
        migrations.RunPython(copier_prix_du_cycle, migrations.RunPython.noop),
    ]
