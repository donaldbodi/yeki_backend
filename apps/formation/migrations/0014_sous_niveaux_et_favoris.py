from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("formation", "0013_certificats_formation"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="departement",
            name="sous_niveaux",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="cours",
            name="sous_niveau",
            field=models.CharField(blank=True, default="", max_length=120),
        ),
        migrations.CreateModel(
            name="ChoixSousNiveau",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sous_niveau", models.CharField(max_length=120)),
                ("modifie_le", models.DateTimeField(auto_now=True)),
                (
                    "apprenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="choix_sous_niveaux",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "departement",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="choix_sous_niveaux",
                        to="formation.departement",
                    ),
                ),
            ],
            options={"db_table": "yeki_choix_sous_niveau"},
        ),
        migrations.AddConstraint(
            model_name="choixsousniveau",
            constraint=models.UniqueConstraint(fields=("apprenant", "departement"), name="unique_choix_sous_niveau"),
        ),
        migrations.CreateModel(
            name="CoursFavori",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "cours",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="favoris", to="formation.cours"
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cours_favoris",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"db_table": "yeki_cours_favori", "ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="coursfavori",
            constraint=models.UniqueConstraint(fields=("user", "cours"), name="unique_cours_favori"),
        ),
        migrations.CreateModel(
            name="LeconFavori",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "lecon",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="favoris", to="formation.lecon"
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="lecon_favoris",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"db_table": "yeki_lecon_favori", "ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="leconfavori",
            constraint=models.UniqueConstraint(fields=("user", "lecon"), name="unique_lecon_favori"),
        ),
    ]
