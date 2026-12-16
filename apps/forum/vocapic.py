"""
Vocapic : images commentées à la voix, jointes à une question ou une
réponse du forum.

Envoi en multipart, une séquence par indice (à partir de 0) :
`vocapic_image_0`, `vocapic_audio_0`, `vocapic_duree_0` (millisecondes),
`vocapic_image_1`, …
"""

import os

from rest_framework import serializers

from apps.forum.models import SequenceVocapic

MAX_SEQUENCES = 10
MAX_OCTETS = 10 * 1024 * 1024
# Liste fermée : les fichiers sont servis depuis /media/ avec un type déduit
# de l'extension (jamais de .html déguisé en audio).
EXTENSIONS_AUDIO = {".m4a", ".mp4", ".aac", ".webm", ".ogg", ".opus", ".wav", ".mp3"}


class SequenceEntreeSerializer(serializers.Serializer):
    image = serializers.ImageField()
    audio = serializers.FileField()
    duree_ms = serializers.IntegerField(min_value=0, max_value=10 * 60 * 1000, default=0)

    def validate_image(self, fichier):
        if fichier.size > MAX_OCTETS:
            raise serializers.ValidationError("Image trop lourde (10 Mo maximum).")
        return fichier

    def validate_audio(self, fichier):
        if os.path.splitext(fichier.name)[1].lower() not in EXTENSIONS_AUDIO:
            raise serializers.ValidationError("Format audio non pris en charge.")
        if fichier.size > MAX_OCTETS:
            raise serializers.ValidationError("Audio trop lourd (10 Mo maximum).")
        return fichier


def lire_sequences(request) -> list:
    """Séquences validées de la requête (liste vide si aucune)."""
    indices = set()
    for cle in request.FILES:
        for prefixe in ("vocapic_image_", "vocapic_audio_"):
            if cle.startswith(prefixe) and cle[len(prefixe) :].isdigit():
                indices.add(int(cle[len(prefixe) :]))
    if not indices:
        return []
    if len(indices) > MAX_SEQUENCES:
        raise serializers.ValidationError(
            {"vocapic": [f"{MAX_SEQUENCES} images commentées au maximum par message."]}
        )
    sequences = []
    for rang, i in enumerate(sorted(indices), start=1):
        entree = {
            "image": request.FILES.get(f"vocapic_image_{i}"),
            "audio": request.FILES.get(f"vocapic_audio_{i}"),
            "duree_ms": request.data.get(f"vocapic_duree_{i}") or 0,
        }
        if not entree["image"] or not entree["audio"]:
            raise serializers.ValidationError(
                {"vocapic": [f"Image {rang} : une image et son commentaire audio sont requis."]}
            )
        serializer = SequenceEntreeSerializer(data=entree)
        if not serializer.is_valid():
            message = next(iter(serializer.errors.values()))[0]
            raise serializers.ValidationError({"vocapic": [f"Image {rang} : {message}"]})
        sequences.append(serializer.validated_data)
    return sequences


def enregistrer_sequences(sequences, *, question=None, reponse=None) -> None:
    for ordre, sequence in enumerate(sequences):
        SequenceVocapic.objects.create(
            question=question, reponse=reponse, ordre=ordre, **sequence
        )


def serialiser_sequences(objet, request) -> list:
    def url(fichier):
        return request.build_absolute_uri(fichier.url) if request else fichier.url

    return [
        {"id": s.id, "image_url": url(s.image), "audio_url": url(s.audio), "duree_ms": s.duree_ms}
        for s in objet.vocapic.all()
    ]
