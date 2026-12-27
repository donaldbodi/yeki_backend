from io import StringIO

import pytest
from django.core.management import call_command

from apps.core.management.commands.notifier_conditions import repere_version
from apps.notifications.models import Notification


def _lancer(*args):
    sortie = StringIO()
    call_command("notifier_conditions", *args, stdout=sortie)
    return sortie.getvalue()


def test_repere_version():
    assert repere_version("27 décembre 2026") == 20261227
    assert repere_version("3 août 2027") == 20270803


@pytest.mark.django_db
def test_seuls_les_enseignants_principaux_actifs_sont_prevenus(
    user_enseignant_principal, user_enseignant, user_enseignant_cadre, user_apprenant
):
    assert "1 notification(s) envoyée(s)" in _lancer()
    notifs = Notification.objects.filter(objet_type="conditions")
    assert list(notifs.values_list("utilisateur", flat=True)) == [user_enseignant_principal.pk]
    n = notifs.get()
    assert n.type == "system" and n.action_route == "/settings"
    assert "ni partagés" in n.contenu and "vendus" in n.contenu


@pytest.mark.django_db
def test_relancer_ne_cree_pas_de_doublon(user_enseignant_principal):
    _lancer()
    assert "0 notification(s) envoyée(s) (1 déjà prévenu(s))" in _lancer()
    assert Notification.objects.filter(objet_type="conditions").count() == 1


@pytest.mark.django_db
def test_essai_n_envoie_rien(user_enseignant_principal):
    assert "1 enseignant(s) principal(aux) à prévenir" in _lancer("--essai")
    assert not Notification.objects.filter(objet_type="conditions").exists()


@pytest.mark.django_db
def test_profil_inactif_ignore(user_enseignant_principal):
    user_enseignant_principal.profile.is_active = False
    user_enseignant_principal.profile.save()
    assert "0 notification(s) envoyée(s)" in _lancer()
