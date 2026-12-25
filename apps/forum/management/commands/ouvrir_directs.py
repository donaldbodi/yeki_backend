"""Ouvre les directs programmés dont l'heure est venue (élèves prévenus) et
termine ceux restés ouverts trop longtemps. Lancée chaque minute par cron."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.forum.directs import DUREE_SEANCE_MAX, ouvrir, terminer
from apps.forum.models import SeanceDirect


class Command(BaseCommand):
    help = "Ouvre les directs programmés à l'heure prévue ; ferme les séances oubliées."

    def handle(self, *args, **options):
        maintenant = timezone.now()
        ouverts = 0
        for seance in SeanceDirect.objects.filter(statut="programme", debut_prevu__lte=maintenant).select_related("animateur"):
            ouvrir(seance)
            ouverts += 1
        fermes = 0
        for seance in SeanceDirect.objects.filter(statut="en_cours", debut_reel__lte=maintenant - DUREE_SEANCE_MAX):
            terminer(seance)
            fermes += 1
        if ouverts or fermes:
            self.stdout.write(f"Directs ouverts : {ouverts}, fermés : {fermes}")
