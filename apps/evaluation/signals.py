"""
Signaux évaluation (P10.3) — remplace 2 des appels manuels dispersés dans
`apps/evaluation/views/devoirs.py` (PublierDevoirView/CorrigerSoumissionView)
par des signaux Django : une notification créée à la main dans une vue est
une notification oubliée dans la vue suivante.

Déclencheurs du catalogue CDC_BACKEND §9.1.1 couverts ici : « Devoir
publié » / « Devoir corrigé ».

Déclencheurs du même catalogue VOLONTAIREMENT LAISSÉS en appel manuel
(champ renommé `action_route`, mais pas convertis en signal) : « Olympiade
créée », « Classement d'olympiade publié », « Gain de rang ». Raison :
contrairement à Devoir/SoumissionDevoir, ni `Olympiade` ni le calcul de
classement ne portent une référence de département/destinataires
directement sur le modèle — les destinataires sont calculés dans la vue à
partir d'un `departement_id` de requête ou d'un service externe
(`ClassementService`). Les convertir en signal exigerait d'ajouter un champ
`Olympiade.departement` (changement de schéma métier hors périmètre de ce
ticket) plutôt que de forcer une abstraction bancale.
"""

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.accounts.models import Profile
from apps.evaluation.models import Devoir, SoumissionDevoir
from apps.notifications.models import creer_notification


@receiver(pre_save, sender=Devoir)
def _memoriser_ancien_est_publie(sender, instance, **kwargs):
    if instance.pk:
        instance._ancien_est_publie = (
            Devoir.objects.filter(pk=instance.pk).values_list("est_publie", flat=True).first()
        )
    else:
        instance._ancien_est_publie = None


@receiver(post_save, sender=Devoir)
def _notifier_devoir_publie(sender, instance, created, **kwargs):
    if created:
        return
    if getattr(instance, "_ancien_est_publie", None) is True or not instance.est_publie:
        return
    # Un devoir d'olympiade (cours_lie=None) n'a pas de cohorte de cours à
    # notifier ici (même garde que l'ancien code dans la vue).
    cours = instance.cours_lie
    if cours is None:
        return

    from apps.core.services import AccesService
    from apps.paiement.models import AbonnementPremium

    departement = cours.departement
    apprenants = Profile.objects.filter(
        user_type="apprenant", cursus=departement.parcours.nom, is_active=True
    ).select_related("user")
    # Forfait cycle terminé : l'apprenant garde les contenus mais ne reçoit
    # plus les devoirs, jusqu'à un nouveau paiement.
    cycle_termine = {
        abo.utilisateur_id
        for abo in AbonnementPremium.objects.filter(
            departement=departement, type_abonnement="cycle", utilisateur__profile__in=apprenants
        )
        if not AccesService.devoirs_accessibles(abo.utilisateur, departement)
    }
    for apprenant in apprenants:
        if apprenant.user_id in cycle_termine:
            continue
        creer_notification(
            utilisateur=apprenant.user,
            type_notif="devoir",
            titre=f"Nouveau devoir : {instance.titre}",
            contenu=f"Le devoir '{instance.titre}' est maintenant disponible dans le cours '{cours.titre}'.",
            objet_id=instance.id,
            objet_type="Devoir",
            action_route=f"/devoirs/{instance.id}",
        )


@receiver(pre_save, sender=SoumissionDevoir)
def _memoriser_ancien_statut_soumission(sender, instance, **kwargs):
    if instance.pk:
        instance._ancien_statut = (
            SoumissionDevoir.objects.filter(pk=instance.pk).values_list("statut", flat=True).first()
        )
    else:
        instance._ancien_statut = None


@receiver(post_save, sender=SoumissionDevoir)
def _notifier_devoir_corrige(sender, instance, created, **kwargs):
    if created:
        return
    ancien = getattr(instance, "_ancien_statut", None)
    if ancien == "corrige" or instance.statut != "corrige":
        return

    note_sur = float(instance.devoir.note_sur)
    creer_notification(
        utilisateur=instance.utilisateur,
        type_notif="correction",
        titre="Devoir corrigé",
        contenu=f"Votre devoir « {instance.devoir.titre} » a été corrigé : {instance.note}/{note_sur}.",
        objet_id=instance.devoir.id,
        objet_type="Devoir",
        action_route=f"/devoirs/{instance.devoir.id}/resultat",
    )


def route_classement(departement):
    """Route Flutter du classement d'un département (`AppPath.departementClassement`)."""
    from urllib.parse import quote

    return f"/departements/{departement.id}/classement?departementNom={quote(departement.nom)}"


@receiver(post_save, sender=SoumissionDevoir)
def _reclasser_apres_correction(sender, instance, created, **kwargs):
    """Une note de devoir compte au classement (note × coefficient) : le
    classement du département est recalculé dès la correction, et
    l'apprenant est prévenu s'il gagne des places."""
    if instance.statut != "corrige" or instance.note is None:
        return
    cours = instance.devoir.cours_lie
    if cours is None:
        return
    from apps.evaluation.services import ClassementService

    departement = cours.departement
    gain = ClassementService.recalculer_et_detecter_gain(instance.utilisateur, departement)
    if gain:
        creer_notification(
            utilisateur=instance.utilisateur,
            type_notif="classement",
            titre="Vous avez gagné des places au classement !",
            contenu=(
                f"Vous êtes passé du rang {gain['ancien_rang']} au rang "
                f"{gain['nouveau_rang']} dans le classement de votre département."
            ),
            objet_type="Departement",
            objet_id=departement.id,
            action_route=route_classement(departement),
        )
