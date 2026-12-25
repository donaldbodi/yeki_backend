"""
Directs vidéo des forums de cours (voir SeanceDirect et apps/forum/livekit.py).

- L'enseignant principal du cours lance un direct ou le programme.
- À l'heure prévue, la séance s'ouvre d'elle-même (commande `ouvrir_directs`
  et première consultation) et les élèves sont prévenus.
- Une seule personne parle à la fois : « Intervenir » donne le micro à un
  élève (droit accordé par le serveur LiveKit lui-même), les autres attendent.
- L'enseignant termine la séance ; l'enregistrement est publié dans le forum.
"""

import logging
import os
import threading
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.files import File
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.forum import livekit
from apps.forum.models import QuestionForum, SeanceDirect

logger = logging.getLogger(__name__)

DUREE_INTERVENTION_MAX = timedelta(minutes=3)
DUREE_SEANCE_MAX = timedelta(hours=6)


def _nom(user) -> str:
    return f"{user.first_name} {user.last_name}".strip() or user.username


def _cours(cours_id):
    from apps.formation.models import Cours

    return Cours.objects.select_related("departement", "enseignant_principal__user").filter(pk=cours_id).first()


def _est_animateur(user, cours) -> bool:
    profil = getattr(user, "profile", None)
    return bool(cours and profil and cours.enseignant_principal_id == profil.pk)


def _peut_suivre(user, cours) -> bool:
    """Membres du forum du cours : ses enseignants et les élèves qui y ont accès."""
    if cours is None:
        return False
    profil = getattr(user, "profile", None)
    if profil is None:
        return False
    if profil.user_type != "apprenant":
        return profil.user_type in ("admin", "enseignant_admin", "enseignant_cadre") or (
            cours.enseignant_principal_id == profil.pk or cours.enseignants.filter(pk=profil.pk).exists()
        )
    from apps.core.services import AccesService

    return AccesService.forum_accessible(user, cours.departement)


def _metadonnees(seance) -> dict:
    return {
        "seance_id": seance.id,
        "titre": seance.titre,
        "animateur": {"id": seance.animateur_id, "nom": _nom(seance.animateur)},
        "intervenant": (
            {"id": seance.intervenant_id, "nom": _nom(seance.intervenant)} if seance.intervenant_id else None
        ),
        "enregistrement": bool(seance.egress_id),
    }


def _publier_metadonnees(seance) -> None:
    try:
        livekit.maj_metadonnees(seance.salle, _metadonnees(seance))
    except livekit.LiveKitIndisponible:
        logger.warning("Direct %s : métadonnées non publiées", seance.id)


def serialiser(seance, user=None, request=None) -> dict:
    return {
        "id": seance.id,
        "cours_id": seance.cours_id,
        "cours_titre": seance.cours_titre,
        "titre": seance.titre,
        "description": seance.description,
        "statut": seance.statut,
        "debut_prevu": seance.debut_prevu.isoformat(),
        "debut_reel": seance.debut_reel.isoformat() if seance.debut_reel else None,
        "fin_reelle": seance.fin_reelle.isoformat() if seance.fin_reelle else None,
        "animateur": {"id": seance.animateur_id, "nom": _nom(seance.animateur)},
        "intervenant": (
            {"id": seance.intervenant_id, "nom": _nom(seance.intervenant)} if seance.intervenant_id else None
        ),
        "est_animateur": bool(user and user.id == seance.animateur_id),
        "video_url": request.build_absolute_uri(seance.video.url) if (request and seance.video) else None,
        "duree_secondes": seance.duree_secondes,
        "question_forum_id": seance.question_forum_id,
    }


def _prevenir_eleves(seance, cours) -> None:
    from apps.formation.statistiques import inscrits_par_departement
    from apps.notifications.models import creer_notification
    from django.contrib.auth.models import User

    if seance.notifie or cours is None:
        return
    ids = inscrits_par_departement([cours.departement_id]).get(cours.departement_id, set())
    for user in User.objects.filter(pk__in=ids):
        creer_notification(
            user,
            "forum",
            "Direct en cours",
            f"« {seance.titre} » a commencé dans le forum de {seance.cours_titre}.",
            objet_id=seance.id,
            objet_type="SeanceDirect",
            action_route="direct",
        )
    seance.notifie = True
    seance.save(update_fields=["notifie"])


def ouvrir(seance, cours=None) -> None:
    """Ouvre la séance (salle LiveKit, statut, élèves prévenus)."""
    if seance.statut != "programme":
        return
    seance.statut = "en_cours"
    seance.debut_reel = timezone.now()
    seance.save(update_fields=["statut", "debut_reel"])
    try:
        livekit.creer_salle(seance.salle, _metadonnees(seance))
    except livekit.LiveKitIndisponible:
        logger.warning("Direct %s : salle non créée à l'ouverture (créée à la première connexion)", seance.id)
    _prevenir_eleves(seance, cours or _cours(seance.cours_id))


def ouvrir_si_l_heure_est_venue(seance) -> None:
    if seance.statut == "programme" and seance.debut_prevu <= timezone.now():
        ouvrir(seance)


def _demarrer_enregistrement(seance) -> None:
    if seance.egress_id or not getattr(settings, "LIVEKIT_ENREGISTREMENT", True):
        return
    chemin = os.path.join(settings.LIVEKIT_DOSSIER_ENREGISTREMENTS, f"direct-{seance.id}-{uuid.uuid4().hex[:8]}.mp4")
    try:
        seance.egress_id = livekit.demarrer_enregistrement(seance.salle, chemin)
        seance.save(update_fields=["egress_id"])
        _publier_metadonnees(seance)
    except livekit.LiveKitIndisponible:
        logger.warning("Direct %s : enregistrement non démarré", seance.id)


def terminer(seance) -> None:
    if seance.statut in ("termine", "annule"):
        return
    seance.statut = "termine"
    seance.fin_reelle = timezone.now()
    seance.intervenant = None
    seance.intervention_depuis = None
    if seance.debut_reel:
        seance.duree_secondes = int((seance.fin_reelle - seance.debut_reel).total_seconds())
    seance.save(update_fields=["statut", "fin_reelle", "intervenant", "intervention_depuis", "duree_secondes"])
    for action in (lambda: livekit.arreter_enregistrement(seance.egress_id), lambda: livekit.supprimer_salle(seance.salle)):
        try:
            action()
        except livekit.LiveKitIndisponible:
            logger.warning("Direct %s : arrêt incomplet côté LiveKit", seance.id)


class DirectsView(APIView):
    """GET /forum/directs/?cours_id= — POST /forum/directs/ (enseignant principal)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        cours = _cours(request.query_params.get("cours_id"))
        if not _peut_suivre(request.user, cours):
            return Response({"detail": "Réservé aux membres de ce forum."}, status=403)
        seances = list(
            SeanceDirect.objects.filter(cours_id=cours.pk)
            .exclude(statut="annule")
            .select_related("animateur", "intervenant")[:50]
        )
        for s in seances:
            ouvrir_si_l_heure_est_venue(s)
        return Response(
            {
                "peut_lancer": _est_animateur(request.user, cours),
                "seances": [serialiser(s, request.user, request) for s in seances],
            }
        )

    def post(self, request):
        cours = _cours(request.data.get("cours_id"))
        if not _est_animateur(request.user, cours):
            return Response({"detail": "Seul l'enseignant principal du cours peut lancer un direct."}, status=403)
        titre = (request.data.get("titre") or "").strip()
        if not titre:
            return Response({"titre": "Donnez un titre au direct."}, status=400)
        debut = request.data.get("debut_prevu")
        debut_prevu = parse_datetime(debut) if debut else timezone.now()
        if debut and debut_prevu is None:
            return Response({"debut_prevu": "Date invalide."}, status=400)
        if timezone.is_naive(debut_prevu):
            debut_prevu = timezone.make_aware(debut_prevu)
        if debut_prevu < timezone.now() - timedelta(minutes=5):
            return Response({"debut_prevu": "La date est déjà passée."}, status=400)
        seance = SeanceDirect.objects.create(
            cours_id=cours.pk,
            cours_titre=cours.titre,
            titre=titre[:200],
            description=(request.data.get("description") or "").strip(),
            animateur=request.user,
            debut_prevu=debut_prevu,
            salle=f"yeki-direct-{uuid.uuid4().hex[:16]}",
        )
        ouvrir_si_l_heure_est_venue(seance)
        return Response(serialiser(seance, request.user, request), status=201)


class _SeanceView(APIView):
    permission_classes = [IsAuthenticated]

    def seance(self, pk):
        return get_object_or_404(SeanceDirect.objects.select_related("animateur", "intervenant"), pk=pk)


class RejoindreDirectView(_SeanceView):
    """POST /forum/directs/<id>/rejoindre/ — jeton d'accès à la salle."""

    def post(self, request, pk):
        seance = self.seance(pk)
        cours = _cours(seance.cours_id)
        animateur = request.user.id == seance.animateur_id
        if not (animateur or _peut_suivre(request.user, cours)):
            return Response({"detail": "Réservé aux membres de ce forum."}, status=403)
        if seance.statut in ("termine", "annule"):
            return Response({"detail": "Ce direct est terminé."}, status=409)
        if not livekit.configure():
            return Response({"detail": "Les directs ne sont pas encore disponibles sur le serveur."}, status=503)
        if animateur and seance.statut == "programme":
            ouvrir(seance, cours)  # l'enseignant peut commencer en avance
        else:
            ouvrir_si_l_heure_est_venue(seance)
        if seance.statut != "en_cours":
            return Response(
                {"detail": "Le direct n'a pas encore commencé.", "debut_prevu": seance.debut_prevu.isoformat()},
                status=409,
            )
        if animateur:
            _demarrer_enregistrement(seance)
        profil = getattr(request.user, "profile", None)
        avatar = request.build_absolute_uri(profil.avatar.url) if profil and getattr(profil, "avatar", None) else ""
        return Response(
            {
                "url": livekit.url_publique(),
                "jeton": livekit.jeton(
                    str(request.user.id),
                    _nom(request.user),
                    seance.salle,
                    animateur=animateur,
                    metadonnees={"avatar": avatar, "animateur": animateur},
                ),
                "seance": serialiser(seance, request.user, request),
            }
        )


class IntervenirView(_SeanceView):
    """POST /forum/directs/<id>/intervenir/ — prendre la parole (une personne à la fois)."""

    @transaction.atomic
    def post(self, request, pk):
        seance = SeanceDirect.objects.select_for_update().get(pk=self.seance(pk).pk)
        if seance.statut != "en_cours":
            return Response({"detail": "Le direct n'est pas en cours."}, status=409)
        if request.user.id == seance.animateur_id:
            return Response({"detail": "L'enseignant a toujours la parole."}, status=400)
        if not _peut_suivre(request.user, _cours(seance.cours_id)):
            return Response({"detail": "Réservé aux membres de ce forum."}, status=403)
        maintenant = timezone.now()
        occupe = (
            seance.intervenant_id
            and seance.intervenant_id != request.user.id
            and seance.intervention_depuis
            and maintenant - seance.intervention_depuis < DUREE_INTERVENTION_MAX
        )
        if occupe:
            return Response(
                {"detail": f"{_nom(seance.intervenant)} a déjà la parole.", "intervenant": _nom(seance.intervenant)},
                status=409,
            )
        precedent = seance.intervenant_id if seance.intervenant_id != request.user.id else None
        seance.intervenant = request.user
        seance.intervention_depuis = maintenant
        seance.save(update_fields=["intervenant", "intervention_depuis"])
        try:
            if precedent:
                livekit.droits_micro(seance.salle, str(precedent), False)
            livekit.droits_micro(seance.salle, str(request.user.id), True)
        except livekit.LiveKitIndisponible:
            transaction.set_rollback(True)
            return Response({"detail": "Le serveur des directs ne répond pas."}, status=503)
        _publier_metadonnees(seance)
        return Response({"intervenant": {"id": request.user.id, "nom": _nom(request.user)}, "duree_max": 180})


class LibererParoleView(_SeanceView):
    """POST /forum/directs/<id>/liberer/ — rendre la parole (l'élève, ou l'enseignant pour la reprendre)."""

    @transaction.atomic
    def post(self, request, pk):
        seance = SeanceDirect.objects.select_for_update().get(pk=self.seance(pk).pk)
        if not seance.intervenant_id:
            return Response({"intervenant": None})
        if request.user.id not in (seance.intervenant_id, seance.animateur_id):
            return Response({"detail": "Seul l'intervenant ou l'enseignant peut rendre la parole."}, status=403)
        identite = str(seance.intervenant_id)
        seance.intervenant = None
        seance.intervention_depuis = None
        seance.save(update_fields=["intervenant", "intervention_depuis"])
        try:
            livekit.droits_micro(seance.salle, identite, False)
        except livekit.LiveKitIndisponible:
            logger.warning("Direct %s : micro non retiré côté LiveKit", seance.id)
        _publier_metadonnees(seance)
        return Response({"intervenant": None})


class TerminerDirectView(_SeanceView):
    """POST /forum/directs/<id>/terminer/ — l'enseignant arrête la séance (ou annule une séance programmée)."""

    def post(self, request, pk):
        seance = self.seance(pk)
        if request.user.id != seance.animateur_id:
            return Response({"detail": "Seul l'enseignant qui anime le direct peut l'arrêter."}, status=403)
        if seance.statut == "programme":
            seance.statut = "annule"
            seance.save(update_fields=["statut"])
        else:
            terminer(seance)
        return Response(serialiser(seance, request.user, request))


def _publier_enregistrement(seance_id: int, chemin: str) -> None:
    """Range la vidéo dans le stockage et la publie comme discussion du forum."""
    try:
        seance = SeanceDirect.objects.select_related("animateur").get(pk=seance_id)
        if not os.path.exists(chemin):
            logger.warning("Direct %s : fichier d'enregistrement introuvable (%s)", seance_id, chemin)
            return
        with open(chemin, "rb") as f:
            seance.video.save(os.path.basename(chemin), File(f), save=False)
        date = timezone.localtime(seance.debut_reel or seance.debut_prevu).strftime("%d/%m/%Y à %Hh%M")
        question = seance.question_forum or QuestionForum.objects.create(
            auteur=seance.animateur,
            contenu=f"Enregistrement du direct « {seance.titre} » du {date}.",
            source="libre",
            cours_id=seance.cours_id,
            cours_titre=seance.cours_titre,
        )
        seance.question_forum = question
        seance.save(update_fields=["video", "question_forum"])
        os.remove(chemin)
    except Exception:
        logger.exception("Direct %s : publication de l'enregistrement en échec", seance_id)


class WebhookLiveKitView(APIView):
    """POST /forum/directs/webhook/ — notifications signées du serveur LiveKit."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        evenement = livekit.verifier_webhook(request.body, request.headers.get("Authorization", ""))
        if evenement is None:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        if evenement.get("event") == "egress_ended":
            info = evenement.get("egressInfo") or evenement.get("egress_info") or {}
            egress_id = info.get("egressId") or info.get("egress_id")
            fichiers = info.get("fileResults") or info.get("file_results") or []
            seance = SeanceDirect.objects.filter(egress_id=egress_id).first() if egress_id else None
            if seance and fichiers:
                chemin = fichiers[0].get("filename") or fichiers[0].get("location") or ""
                threading.Thread(target=_publier_enregistrement, args=(seance.id, chemin), daemon=True).start()
        return Response({"ok": True})
