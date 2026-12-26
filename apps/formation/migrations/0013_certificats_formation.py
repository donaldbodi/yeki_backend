from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("formation", "0012_niveaux_series_secondaire"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="departement",
            name="modele_certificat",
            field=models.ImageField(
                blank=True,
                help_text="Image modèle du certificat (zones du nom et des détails laissées vides)",
                null=True,
                upload_to="departements/certificats/",
            ),
        ),
        migrations.AddField(
            model_name="departement",
            name="certificat_position_nom",
            field=models.FloatField(default=0.45, help_text="Hauteur du nom sur le modèle (0 = haut, 1 = bas)"),
        ),
        migrations.AddField(
            model_name="departement",
            name="certificat_position_details",
            field=models.FloatField(
                default=0.62, help_text="Hauteur de la ligne de détails (0 = haut, 1 = bas)"
            ),
        ),
        migrations.AddField(
            model_name="departement",
            name="certificat_couleur_texte",
            field=models.CharField(default="#1F2937", max_length=7),
        ),
        migrations.CreateModel(
            name="CertificatFormation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("numero", models.CharField(max_length=30, unique=True)),
                ("nom_affiche", models.CharField(max_length=200)),
                ("fichier", models.FileField(upload_to="certificats/")),
                ("delivre_le", models.DateTimeField(auto_now_add=True)),
                (
                    "apprenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="certificats_formation",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "departement",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="certificats",
                        to="formation.departement",
                    ),
                ),
            ],
            options={
                "db_table": "yeki_certificat_formation",
                "ordering": ["-delivre_le"],
                "constraints": [
                    models.UniqueConstraint(fields=("apprenant", "departement"), name="unique_certificat_formation")
                ],
            },
        ),
    ]
