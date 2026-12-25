from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("evaluation", "0015_alter_choix_texte_alter_choixreponse_texte")]

    operations = [
        migrations.AddField(
            model_name="reponsedevoir",
            name="photo",
            field=models.ImageField(blank=True, null=True, upload_to="devoirs/reponses/"),
        ),
        migrations.AddField(
            model_name="soumissiondevoir",
            name="copie_corrigee",
            field=models.FileField(blank=True, null=True, upload_to="devoirs/copies_corrigees/"),
        ),
    ]
