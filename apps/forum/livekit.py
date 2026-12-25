"""
Client minimal du serveur LiveKit (logiciel libre, auto-hébergé) pour les
directs du forum : jetons d'accès, droits de publication (tour de parole),
métadonnées de la salle, enregistrement (Egress) et vérification des
notifications (webhooks).

Pas de dépendance supplémentaire : les jetons LiveKit sont des JWT HS256
signés avec le secret de l'API, et l'API serveur est du JSON sur HTTP
(Twirp).

Réglages (.env) : LIVEKIT_API_KEY, LIVEKIT_API_SECRET, LIVEKIT_URL_PUBLIQUE
(adresse WebSocket donnée aux applications, ex. wss://api.yekigroupe.com/livekit)
et LIVEKIT_URL_INTERNE (adresse HTTP du serveur vue depuis l'API, ex.
http://livekit:7880).
"""

import base64
import hashlib
import hmac
import json
import time

import requests
from django.conf import settings


class LiveKitIndisponible(Exception):
    pass


def configure() -> bool:
    return bool(getattr(settings, "LIVEKIT_API_KEY", "") and getattr(settings, "LIVEKIT_API_SECRET", ""))


def url_publique() -> str:
    return getattr(settings, "LIVEKIT_URL_PUBLIQUE", "")


def _b64(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode("ascii")


def _signer(charge: dict) -> str:
    entete = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    corps = _b64(json.dumps(charge, separators=(",", ":")).encode())
    signature = hmac.new(settings.LIVEKIT_API_SECRET.encode(), f"{entete}.{corps}".encode(), hashlib.sha256).digest()
    return f"{entete}.{corps}.{_b64(signature)}"


def jeton(identite: str, nom: str, salle: str, *, animateur: bool, metadonnees: dict | None = None, duree: int = 6 * 3600) -> str:
    """
    Jeton d'accès à une salle. L'animateur (enseignant principal) publie
    caméra et micro et administre la salle. Un élève peut publier sa caméra
    (coupée par défaut côté application) mais pas son micro : il ne l'obtient
    que pendant son intervention (voir `droits_micro`).
    """
    maintenant = int(time.time())
    video = {
        "room": salle,
        "roomJoin": True,
        "canSubscribe": True,
        "canPublishData": True,
        "canPublish": True,
    }
    if animateur:
        video["roomAdmin"] = True
    else:
        video["canPublishSources"] = ["camera"]
    charge = {
        "iss": settings.LIVEKIT_API_KEY,
        "sub": identite,
        "name": nom,
        "nbf": maintenant - 10,
        "exp": maintenant + duree,
        "video": video,
        "metadata": json.dumps(metadonnees or {}, ensure_ascii=False),
    }
    return _signer(charge)


def _jeton_admin(salle: str = "", egress: bool = False) -> str:
    maintenant = int(time.time())
    video = {"roomAdmin": True, "roomCreate": True, "roomList": True}
    if salle:
        video["room"] = salle
    if egress:
        video["roomRecord"] = True
    return _signer({"iss": settings.LIVEKIT_API_KEY, "nbf": maintenant - 10, "exp": maintenant + 600, "video": video})


def _appeler(service: str, methode: str, corps: dict, *, salle: str = "", egress: bool = False) -> dict:
    if not configure():
        raise LiveKitIndisponible("Les directs ne sont pas configurés sur le serveur.")
    url = f"{settings.LIVEKIT_URL_INTERNE.rstrip('/')}/twirp/livekit.{service}/{methode}"
    try:
        reponse = requests.post(
            url,
            json=corps,
            headers={"Authorization": f"Bearer {_jeton_admin(salle, egress)}"},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise LiveKitIndisponible("Le serveur des directs ne répond pas.") from exc
    if reponse.status_code >= 400:
        raise LiveKitIndisponible(f"Serveur des directs : erreur {reponse.status_code}.")
    return reponse.json() if reponse.content else {}


def creer_salle(salle: str, metadonnees: dict) -> dict:
    return _appeler(
        "RoomService",
        "CreateRoom",
        {"name": salle, "empty_timeout": 600, "metadata": json.dumps(metadonnees, ensure_ascii=False)},
        salle=salle,
    )


def maj_metadonnees(salle: str, metadonnees: dict) -> None:
    _appeler(
        "RoomService",
        "UpdateRoomMetadata",
        {"room": salle, "metadata": json.dumps(metadonnees, ensure_ascii=False)},
        salle=salle,
    )


def droits_micro(salle: str, identite: str, autorise: bool) -> None:
    """Donne (ou retire) le micro à un élève : une seule intervention à la fois."""
    sources = ["camera", "microphone"] if autorise else ["camera"]
    _appeler(
        "RoomService",
        "UpdateParticipant",
        {
            "room": salle,
            "identity": identite,
            "permission": {
                "can_subscribe": True,
                "can_publish": True,
                "can_publish_data": True,
                "can_publish_sources": [s.upper() for s in sources],
            },
        },
        salle=salle,
    )


def supprimer_salle(salle: str) -> None:
    _appeler("RoomService", "DeleteRoom", {"room": salle}, salle=salle)


def demarrer_enregistrement(salle: str, chemin_fichier: str) -> str:
    """Enregistrement de la salle (image de l'orateur, son de toutes les
    interventions) dans un fichier MP4. Renvoie l'identifiant de l'egress."""
    resultat = _appeler(
        "Egress",
        "StartRoomCompositeEgress",
        {
            "room_name": salle,
            "layout": "speaker",
            "file_outputs": [{"file_type": "MP4", "filepath": chemin_fichier}],
        },
        salle=salle,
        egress=True,
    )
    return resultat.get("egress_id", "")


def arreter_enregistrement(egress_id: str) -> None:
    if egress_id:
        _appeler("Egress", "StopEgress", {"egress_id": egress_id}, egress=True)


def verifier_webhook(corps: bytes, autorisation: str) -> dict | None:
    """
    Vérifie une notification LiveKit : en-tête Authorization = JWT signé avec
    le secret de l'API, dont `sha256` est l'empreinte (base64) du corps.
    Renvoie l'événement, ou None s'il n'est pas authentique.
    """
    if not configure() or not autorisation:
        return None
    jeton_recu = autorisation.split(" ", 1)[-1]
    try:
        entete, charge, signature = jeton_recu.split(".")
        attendue = _b64(
            hmac.new(settings.LIVEKIT_API_SECRET.encode(), f"{entete}.{charge}".encode(), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(attendue, signature):
            return None
        donnees = json.loads(base64.urlsafe_b64decode(charge + "=" * (-len(charge) % 4)))
        if donnees.get("iss") != settings.LIVEKIT_API_KEY or donnees.get("exp", 0) < time.time():
            return None
        empreinte = base64.b64encode(hashlib.sha256(corps).digest()).decode()
        if not hmac.compare_digest(donnees.get("sha256", ""), empreinte):
            return None
        return json.loads(corps)
    except (ValueError, json.JSONDecodeError):
        return None
