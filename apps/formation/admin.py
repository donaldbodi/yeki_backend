from django.contrib import admin

from apps.formation.models import DepartementSuivi, Niveau


@admin.register(Niveau)
class NiveauAdmin(admin.ModelAdmin):
    list_display = ("nom", "section", "ordre", "actif")
    list_filter = ("section", "actif")
    list_editable = ("ordre", "actif")
    search_fields = ("nom",)


@admin.register(DepartementSuivi)
class DepartementSuiviAdmin(admin.ModelAdmin):
    list_display = ("apprenant", "departement", "masque", "ajoute_le")
    list_filter = ("masque", "departement__parcours__type_parcours")
    search_fields = ("apprenant__username", "departement__nom")
    raw_id_fields = ("apprenant", "departement")
