from django.db import migrations, models

TYPES_ABONNEMENT = [("mensuel", "Mensuel"), ("cycle", "Cycle"), ("annuel", "Annuel")]


class Migration(migrations.Migration):
    dependencies = [
        ("paiement", "0006_demandepaiementmanuelle_montant_presentiel"),
    ]

    operations = [
        migrations.AddField(
            model_name="abonnementpremium",
            name="fin_cycle",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="abonnementpremium",
            name="type_abonnement",
            field=models.CharField(choices=TYPES_ABONNEMENT, max_length=10),
        ),
        migrations.AlterField(
            model_name="demandepaiementmanuelle",
            name="type_abonnement",
            field=models.CharField(blank=True, choices=TYPES_ABONNEMENT, default="", max_length=10),
        ),
        migrations.AlterField(
            model_name="paiement",
            name="type_paiement",
            field=models.CharField(
                choices=[
                    ("abonnement_mensuel", "Abonnement mensuel cursus"),
                    ("abonnement_annuel", "Abonnement annuel cursus"),
                    ("abonnement_cycle", "Abonnement sur un cycle"),
                    ("acces_departement", "Accès département (concours/formation)"),
                    ("olympiade", "Participation olympiade"),
                    ("olympiade_participation", "Participation apprenant à une olympiade"),
                    ("recharge_wallet", "Recharge portefeuille (manuel)"),
                    ("supplement_presentiel", "Supplément présentiel"),
                ],
                max_length=25,
            ),
        ),
    ]
