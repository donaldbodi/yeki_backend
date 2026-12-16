import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("forum", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="SequenceVocapic",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("ordre", models.PositiveSmallIntegerField(default=0)),
                ("image", models.ImageField(upload_to="forum/vocapic/images/")),
                ("audio", models.FileField(upload_to="forum/vocapic/audios/")),
                ("duree_ms", models.PositiveIntegerField(default=0)),
                (
                    "question",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="vocapic",
                        to="forum.questionforum",
                    ),
                ),
                (
                    "reponse",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="vocapic",
                        to="forum.reponsequestion",
                    ),
                ),
            ],
            options={
                "db_table": "yeki_sequencevocapic",
                "ordering": ["ordre", "id"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("question__isnull", False), ("reponse__isnull", True)),
                            models.Q(("question__isnull", True), ("reponse__isnull", False)),
                            _connector="OR",
                        ),
                        name="vocapic_question_ou_reponse",
                    )
                ],
            },
        ),
    ]
