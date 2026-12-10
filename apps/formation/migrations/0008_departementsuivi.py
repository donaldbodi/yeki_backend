import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("formation", "0007_niveau"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="DepartementSuivi",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("masque", models.BooleanField(default=False)),
                ("ajoute_le", models.DateTimeField(auto_now_add=True)),
                (
                    "apprenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="departements_suivis",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "departement",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="suivis",
                        to="formation.departement",
                    ),
                ),
            ],
            options={
                "db_table": "yeki_departement_suivi",
                "ordering": ["-ajoute_le"],
                "constraints": [
                    models.UniqueConstraint(fields=("apprenant", "departement"), name="unique_departement_suivi")
                ],
            },
        ),
    ]
