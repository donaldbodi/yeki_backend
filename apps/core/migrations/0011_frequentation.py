from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0010_ia_sonnet_5_5_seuils"),
    ]

    operations = [
        migrations.CreateModel(
            name="Frequentation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("jour", models.DateField()),
                (
                    "source",
                    models.CharField(
                        choices=[
                            ("site", "Site vitrine"),
                            ("web", "Yéki Web"),
                            ("android", "Téléchargement Android"),
                        ],
                        max_length=10,
                    ),
                ),
                ("empreinte", models.CharField(max_length=64)),
                ("nombre", models.PositiveIntegerField(default=1)),
            ],
            options={
                "db_table": "yeki_frequentation",
                "indexes": [models.Index(fields=["source", "jour"], name="yeki_freq_source_jour")],
                "constraints": [
                    models.UniqueConstraint(fields=("jour", "source", "empreinte"), name="unique_frequentation_jour")
                ],
            },
        ),
    ]
