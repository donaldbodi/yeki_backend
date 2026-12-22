import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("formation", "0001_initial"),
        ("ia", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReponseIAPartagee",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("cle", models.CharField(max_length=64, unique=True)),
                ("question", models.TextField()),
                ("reponse", models.TextField()),
                ("modele", models.CharField(blank=True, max_length=60)),
                ("nb_reutilisations", models.PositiveIntegerField(default=0)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("reutilisee_le", models.DateTimeField(blank=True, null=True)),
                (
                    "cours",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ia_reponses_partagees",
                        to="formation.cours",
                    ),
                ),
            ],
            options={
                "verbose_name": "Réponse Yéki IA partagée",
                "verbose_name_plural": "Réponses Yéki IA partagées",
                "db_table": "yeki_ia_reponse_partagee",
            },
        ),
    ]
