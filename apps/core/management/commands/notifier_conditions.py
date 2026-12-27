"""
Prévient les enseignants principaux d'une mise à jour des conditions
d'utilisation (notification dans l'application + push).

    python manage.py notifier_conditions            # envoie
    python manage.py notifier_conditions --essai    # compte sans rien envoyer

Une seule notification par enseignant et par version des conditions : la
commande peut être relancée sans doublon (repère : objet_type="conditions",
objet_id = date de la version au format AAAAMMJJ).
"""

from django.core.management.base import BaseCommand

from apps.core.views import DATES_DOCUMENTS_LEGAUX, DATE_DOCUMENTS_LEGAUX
from apps.notifications.models import Notification, creer_notification

MOIS = {
    "janvier": 1, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12,
}

TITRE = "Nouvelles conditions d'utilisation"
CONTENU = (
    "Les conditions d'utilisation de Yéki ont été mises à jour le {date}. "
    "Nouveauté pour les enseignants principaux : les documents de cours que vous intégrez "
    "(PDF, vidéos, suppléments) sont en libre consultation dans Yéki, mais ils ne peuvent être "
    "ni partagés volontairement hors de Yéki ni vendus. "
    "À lire dans Paramètres → Conditions d'utilisation (section 9)."
)


def repere_version(date_texte: str) -> int:
    """« 27 décembre 2026 » → 20261227."""
    jour, mois, annee = date_texte.split()
    return int(annee) * 10000 + MOIS[mois.lower()] * 100 + int(jour)


def destinataires():
    from apps.accounts.models import Profile

    return [
        p.user
        for p in Profile.objects.filter(
            user_type="enseignant_principal", is_active=True, user__is_active=True
        ).select_related("user")
    ]


class Command(BaseCommand):
    help = "Notifie les enseignants principaux de la mise à jour des conditions d'utilisation."

    def add_arguments(self, parser):
        parser.add_argument("--essai", action="store_true", help="Compte les destinataires sans rien envoyer.")

    def handle(self, *args, **options):
        date_texte = DATES_DOCUMENTS_LEGAUX.get("conditions", DATE_DOCUMENTS_LEGAUX)
        repere = repere_version(date_texte)
        deja = set(
            Notification.objects.filter(objet_type="conditions", objet_id=repere).values_list(
                "utilisateur_id", flat=True
            )
        )
        a_prevenir = [u for u in destinataires() if u.pk not in deja]
        if options["essai"]:
            self.stdout.write(f"{len(a_prevenir)} enseignant(s) principal(aux) à prévenir ({len(deja)} déjà prévenu(s)).")
            return
        contenu = CONTENU.format(date=date_texte)
        envoyees = 0
        for user in a_prevenir:
            if creer_notification(
                user,
                "system",
                TITRE,
                contenu,
                objet_id=repere,
                objet_type="conditions",
                action_route="/settings",
            ) is not False:
                envoyees += 1
        self.stdout.write(f"{envoyees} notification(s) envoyée(s) ({len(deja)} déjà prévenu(s)).")
