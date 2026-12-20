"""
Yéki IA (décision de l'utilisateur, décembre 2026) :
- modèle : Claude Sonnet 5.5 ;
- prix plancher par requête : 5 FCFA ;
- solde minimum pour utiliser l'IA : 10 FCFA.
Les valeurs restent modifiables ensuite dans l'admin (Paramètres système).
"""

from django.core.cache import cache
from django.db import migrations

VALEURS = {
    "modele_ia": ("claude-sonnet-5-5", "string", "Modèle Claude utilisé par Yéki IA."),
    "plancher_prix_ia": ("5", "int", "Prix minimum facturé par requête Yéki IA (FCFA)."),
    "solde_min_ia": ("10", "int", "Solde minimum du compte pour utiliser Yéki IA (FCFA)."),
}
ANCIENNES = {"modele_ia": "claude-haiku-5-5", "plancher_prix_ia": "1", "solde_min_ia": "20"}


def _vider_cache():
    # ParametreSysteme.get() met les valeurs en cache sans expiration, et le
    # signal d'invalidation ne s'exécute pas pour les modèles de migration.
    for cle in VALEURS:
        cache.delete(f"parametre_systeme:{cle}")


def appliquer(apps, schema_editor):
    ParametreSysteme = apps.get_model("core", "ParametreSysteme")
    for cle, (valeur, type_, description) in VALEURS.items():
        parametre, cree = ParametreSysteme.objects.get_or_create(
            cle=cle, defaults={"valeur": valeur, "type": type_, "description": description}
        )
        if not cree:
            parametre.valeur = valeur
            if not parametre.description:
                parametre.description = description
            parametre.save(update_fields=["valeur", "description"])
    _vider_cache()


def revenir(apps, schema_editor):
    ParametreSysteme = apps.get_model("core", "ParametreSysteme")
    for cle, valeur in ANCIENNES.items():
        ParametreSysteme.objects.filter(cle=cle).update(valeur=valeur)
    _vider_cache()


class Migration(migrations.Migration):
    dependencies = [("core", "0009_modele_ia_haiku_5_5")]

    operations = [migrations.RunPython(appliquer, revenir)]
