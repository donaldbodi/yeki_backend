"""
Le solde du portefeuille peut devenir négatif (dette Yéki IA, décision de
l'utilisateur, décembre 2026) : PositiveIntegerField (contrainte >= 0 en
base) → IntegerField. Aucune donnée modifiée.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("paiement", "0007_forfait_cycle")]

    operations = [
        migrations.AlterField(
            model_name="yekiwallet",
            name="solde",
            field=models.IntegerField(default=0, help_text="Solde en FCFA (négatif = dette)"),
        ),
    ]
