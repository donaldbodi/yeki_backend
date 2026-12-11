from django.db import migrations, models


class Migration(migrations.Migration):
    """Comptes liés par changement de niveau : groupe partagé, téléphone
    partageable entre comptes d'un même groupe."""

    dependencies = [
        ("accounts", "0006_profile_ecole"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="profile", name="yeki_profile_phone_unique"),
        migrations.AddField(
            model_name="profile",
            name="groupe_comptes",
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
    ]
