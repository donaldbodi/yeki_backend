"""
Compteurs de fréquentation (visites du site, de Yéki Web, téléchargements
Android), affichés à l'administrateur général.

Les robots (moteurs de recherche, aperçus de liens) ne sont pas comptés.
Un visiteur est reconnu, pour la journée seulement, par un hachage salé de
son adresse IP et de son navigateur : rien de personnel n'est conservé.
"""

import hashlib
import re
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.core.models import Frequentation

_ROBOTS = re.compile(
    r"bot|crawl|spider|slurp|preview|facebookexternalhit|whatsapp|telegram|curl|wget|python|"
    r"headless|monitor|uptime|lighthouse",
    re.IGNORECASE,
)


def _ip(request) -> str:
    transmis = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return transmis.split(",")[0].strip() if transmis else request.META.get("REMOTE_ADDR", "")


def est_robot(request) -> bool:
    agent = request.META.get("HTTP_USER_AGENT", "")
    return not agent or bool(_ROBOTS.search(agent))


def enregistrer(request, source: str) -> None:
    """Compte un passage ; ne lève jamais d'erreur (simple statistique)."""
    if est_robot(request):
        return
    jour = timezone.localdate()
    brut = f"{settings.SECRET_KEY}|{jour}|{_ip(request)}|{request.META.get('HTTP_USER_AGENT', '')}"
    empreinte = hashlib.sha256(brut.encode()).hexdigest()
    try:
        mis_a_jour = Frequentation.objects.filter(jour=jour, source=source, empreinte=empreinte).update(
            nombre=F("nombre") + 1
        )
        if not mis_a_jour:
            with transaction.atomic():
                Frequentation.objects.create(jour=jour, source=source, empreinte=empreinte)
    except IntegrityError:
        Frequentation.objects.filter(jour=jour, source=source, empreinte=empreinte).update(
            nombre=F("nombre") + 1
        )
    except Exception:  # noqa: BLE001 — une statistique ne casse jamais une page
        pass


def _compte(source, depuis=None) -> dict:
    qs = Frequentation.objects.filter(source=source)
    if depuis is not None:
        qs = qs.filter(jour__gte=depuis)
    return {"visiteurs": qs.count(), "total": qs.aggregate(n=Sum("nombre"))["n"] or 0}


def resume() -> dict:
    """Chiffres du tableau de bord : total, 30 derniers jours, aujourd'hui."""
    aujourdhui = timezone.localdate()
    il_y_a_30j = aujourdhui - timedelta(days=29)
    sortie = {}
    for source in ("site", "web", "android"):
        sortie[source] = {
            "total": _compte(source),
            "trente_jours": _compte(source, il_y_a_30j),
            "aujourdhui": _compte(source, aujourdhui),
        }
    return sortie
