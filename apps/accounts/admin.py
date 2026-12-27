from django.contrib import admin

from apps.accounts.models import Ecole


@admin.register(Ecole)
class EcoleAdmin(admin.ModelAdmin):
    """Liste des écoles proposées aux apprenants : ajout d'un établissement manquant (nom réel)."""

    list_display = ("nom", "categorie", "statut", "ville", "region", "source", "actif")
    list_filter = ("categorie", "statut", "region", "source", "actif")
    search_fields = ("nom", "ville", "departement")
    readonly_fields = ("osm_id",)
