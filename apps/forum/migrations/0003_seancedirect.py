import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("forum", "0002_sequencevocapic"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SeanceDirect",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("cours_id", models.IntegerField(db_index=True)),
                ("cours_titre", models.CharField(blank=True, max_length=255)),
                ("titre", models.CharField(max_length=200)),
                ("description", models.TextField(blank=True)),
                (
                    "statut",
                    models.CharField(
                        choices=[("programme", "Programmé"), ("en_cours", "En cours"), ("termine", "Terminé"), ("annule", "Annulé")],
                        db_index=True,
                        default="programme",
                        max_length=12,
                    ),
                ),
                ("debut_prevu", models.DateTimeField()),
                ("debut_reel", models.DateTimeField(blank=True, null=True)),
                ("fin_reelle", models.DateTimeField(blank=True, null=True)),
                ("salle", models.CharField(max_length=80, unique=True)),
                ("notifie", models.BooleanField(default=False, help_text="Élèves prévenus de l'ouverture")),
                ("intervention_depuis", models.DateTimeField(blank=True, null=True)),
                ("egress_id", models.CharField(blank=True, max_length=80)),
                ("video", models.FileField(blank=True, null=True, upload_to="forum/directs/")),
                ("duree_secondes", models.PositiveIntegerField(default=0)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                (
                    "animateur",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="directs_animes", to=settings.AUTH_USER_MODEL),
                ),
                (
                    "intervenant",
                    models.ForeignKey(
                        blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                        related_name="interventions_direct", to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "question_forum",
                    models.OneToOneField(
                        blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                        related_name="seance_direct", to="forum.questionforum",
                    ),
                ),
            ],
            options={"db_table": "yeki_forum_seance_direct", "ordering": ["-debut_prevu"]},
        ),
    ]
