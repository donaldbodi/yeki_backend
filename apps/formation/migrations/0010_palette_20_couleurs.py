# Palette des cours : 8 couleurs ajoutées (20 en tout).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("formation", "0009_prix_cycle"),
    ]

    operations = [
        migrations.AlterField(
            model_name="cours",
            name="color_code",
            field=models.CharField(
                choices=[
                    ("#2E7CAD", "Azur"),
                    ("#5F6BD4", "Bleu"),
                    ("#8A5CD4", "Indigo"),
                    ("#BB39CB", "Violet"),
                    ("#CB3B92", "Magenta"),
                    ("#CD4453", "Rose"),
                    ("#AE612E", "Orange"),
                    ("#817622", "Ambre"),
                    ("#5C8022", "Lime"),
                    ("#2E8624", "Vert"),
                    ("#23854A", "Émeraude"),
                    ("#238278", "Turquoise"),
                    ("#1A5276", "Yéki"),
                    ("#237F96", "Pétrole"),
                    ("#4772CA", "Marine"),
                    ("#5C7890", "Ardoise"),
                    ("#4E7F68", "Sauge"),
                    ("#9D6A1E", "Ocre"),
                    ("#BD563C", "Brique"),
                    ("#A75C8C", "Prune"),
                ],
                default="#2E7CAD",
                help_text="Couleur d'accentuation du cours, choisie parmi la palette YÉKI officielle (voir COURSE_COLOR_PALETTE).",
                max_length=7,
            ),
        ),
    ]
