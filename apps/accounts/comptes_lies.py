"""
Comptes liés d'un apprenant.

Changer de niveau crée un nouveau compte (nouveau nom d'utilisateur) rattaché
au même `Profile.groupe_comptes` que l'ancien. Les comptes d'un groupe :

- partagent l'e-mail et le téléphone, qui restent uniques entre groupes
  (inscription directe, modification du profil) ;
- partagent le mot de passe et les informations personnelles : toute
  modification sur l'un est appliquée à tous (`propager_*`) ;
- sont proposés au choix à la connexion par e-mail ou téléphone, et depuis
  les paramètres (changement de compte sans ressaisir le mot de passe).

Le niveau, le parcours, le département, l'école, les abonnements et toute la
progression restent propres à chaque compte.
"""

import uuid

from django.contrib.auth.models import User
from rest_framework.authtoken.models import Token

from apps.accounts.models import Profile

# Champs personnels partagés par tous les comptes d'un groupe.
CHAMPS_USER_PARTAGES = ("first_name", "last_name", "email")
CHAMPS_PROFIL_PARTAGES = ("phone", "date_naissance", "avatar", "ville")


def comptes_du_groupe(user) -> list:
    """Utilisateurs du groupe de `user`, lui compris (ordre de création)."""
    profil = getattr(user, "profile", None)
    if not profil or not profil.groupe_comptes:
        return [user]
    return list(
        User.objects.filter(profile__groupe_comptes=profil.groupe_comptes).order_by("id")
    )


def autres_comptes(user) -> list:
    return [u for u in comptes_du_groupe(user) if u.pk != user.pk]


def ids_du_groupe(user) -> list:
    return [u.pk for u in comptes_du_groupe(user)]


def groupe_de(user) -> uuid.UUID:
    """Groupe de `user`, créé s'il n'en a pas encore."""
    profil = user.profile
    if not profil.groupe_comptes:
        profil.groupe_comptes = uuid.uuid4()
        profil.save(update_fields=["groupe_comptes"])
    return profil.groupe_comptes


def meme_groupe(a, b) -> bool:
    return a.pk == b.pk or b.pk in ids_du_groupe(a)


def propager_informations(user) -> None:
    """Recopie les informations personnelles de `user` sur ses comptes liés."""
    autres = autres_comptes(user)
    if not autres:
        return
    profil = user.profile
    valeurs_user = {champ: getattr(user, champ) for champ in CHAMPS_USER_PARTAGES}
    valeurs_profil = {champ: getattr(profil, champ) for champ in CHAMPS_PROFIL_PARTAGES}
    valeurs_profil["avatar"] = profil.avatar.name if profil.avatar else ""
    ids = [u.pk for u in autres]
    User.objects.filter(pk__in=ids).update(**valeurs_user)
    Profile.objects.filter(user_id__in=ids).update(**valeurs_profil)


def propager_mot_de_passe(user) -> None:
    """Même mot de passe sur tous les comptes liés ; leurs sessions ouvertes
    sont fermées, comme celle du compte modifié."""
    ids = [u.pk for u in autres_comptes(user)]
    if not ids:
        return
    User.objects.filter(pk__in=ids).update(password=user.password)
    Token.objects.filter(user_id__in=ids).delete()


def telephone_pris(numero: str, user=None) -> bool:
    """Numéro déjà utilisé par un compte hors du groupe de `user`."""
    if not numero:
        return False
    qs = Profile.objects.filter(phone=numero)
    if user is not None:
        qs = qs.exclude(user_id__in=ids_du_groupe(user))
    return qs.exists()


def email_pris(email: str, user=None) -> bool:
    """E-mail déjà utilisé par un compte hors du groupe de `user`."""
    if not email:
        return False
    qs = User.objects.filter(email__iexact=email)
    if user is not None:
        qs = qs.exclude(pk__in=ids_du_groupe(user))
    return qs.exists()


def resume_compte(user, actuel=None, request=None) -> dict:
    """Ce qu'il faut pour reconnaître un compte dans une liste de choix."""
    profil = getattr(user, "profile", None)
    departement = profil.departement if profil else None
    avatar = None
    if profil is not None and profil.avatar:
        try:
            avatar = profil.avatar.url
            if request is not None:
                avatar = request.build_absolute_uri(avatar)
        except ValueError:
            avatar = None
    return {
        "id": user.pk,
        "username": user.username,
        "nom": f"{user.first_name} {user.last_name}".strip() or user.username,
        "avatar_url": avatar,
        "niveau": (profil.niveau if profil else "") or "",
        "parcours": (profil.cursus if profil else "") or "",
        "departement": departement.nom if departement else "",
        "role": (profil.user_type if profil else "") or "",
        "en_attente": bool(profil) and not profil.is_active,
        "actuel": actuel is not None and user.pk == actuel.pk,
    }
