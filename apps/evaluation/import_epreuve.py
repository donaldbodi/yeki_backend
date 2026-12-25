"""
Import d'une épreuve photographiée (exercice ou devoir).

L'enseignant photographie une épreuve (une ou plusieurs pages). Claude lit les
photos et renvoie sa structure : énoncés, questions de chaque énoncé, choix
éventuels, et l'emplacement des schémas. Les schémas sont découpés dans les
photos puis nettoyés (contraste, netteté, fond blanchi, agrandissement) et
insérés à leur place dans l'énoncé. Le résultat est un brouillon que
l'enseignant relit et complète (forme de réponse, bonnes réponses) avant
l'enregistrement.

Le coût de l'analyse est pris en charge par Yéki (décision produit) : il est
journalisé, jamais facturé à l'enseignant.
"""

import base64
import html
import io
import json
import logging
import re
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageFilter, ImageOps

from apps.ia.services import ANTHROPIC_API_KEY, _client_claude, modele_ia

logger = logging.getLogger(__name__)

PHOTOS_MAX = 6
COTE_MAX_ANALYSE = 1600  # px : lisible par Claude, coût maîtrisé
TOKENS_SORTIE_MAX = 12000

_SCHEMA = {
    "type": "object",
    "properties": {
        "type_document": {"type": "string", "enum": ["exercice", "epreuve"]},
        "titre": {"type": "string"},
        "enonces": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "texte": {"type": "string"},
                    "questions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "texte": {"type": "string"},
                                "choix": {"type": "array", "items": {"type": "string"}},
                                "points": {"type": "number"},
                            },
                            "required": ["texte", "choix", "points"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["texte", "questions"],
                "additionalProperties": False,
            },
        },
        "figures": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "numero": {"type": "integer"},
                    "photo": {"type": "integer"},
                    "x0": {"type": "integer"},
                    "y0": {"type": "integer"},
                    "x1": {"type": "integer"},
                    "y1": {"type": "integer"},
                    "legende": {"type": "string"},
                },
                "required": ["numero", "photo", "x0", "y0", "x1", "y1", "legende"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["type_document", "titre", "enonces", "figures"],
    "additionalProperties": False,
}

_CONSIGNE = """Tu transcris une épreuve scolaire photographiée (une ou plusieurs photos, dans l'ordre des pages) pour une plateforme éducative.

Rends sa structure :
- type_document : « exercice » s'il n'y a qu'un seul exercice, « epreuve » s'il y en a plusieurs (exercices, parties, problèmes).
- titre : le titre de l'épreuve ou de l'exercice, sinon une courte description du sujet.
- enonces : un élément par exercice ou partie. « texte » contient le texte d'introduction ou les données de l'exercice, SANS ses questions numérotées. « questions » contient chaque question ou sous-question, dans l'ordre, avec sa numérotation d'origine en tête (« 1) », « a. »…).
- choix : les propositions si la question est un QCM écrit sur la feuille (sans leur lettre), sinon une liste vide.
- points : le barème indiqué pour la question, sinon 0.
- figures : chaque schéma, figure, graphique, tableau dessiné ou image. photo = numéro de la photo (1 pour la première). x0, y0, x1, y1 = rectangle qui l'entoure, en millièmes de la largeur et de la hauteur de la photo (0 à 1000), en englobant toute la figure avec une petite marge. Place la marque [[FIGURE n]] (n = numero) à l'endroit exact de la figure dans le texte de l'énoncé ou de la question.

Règles de transcription :
- Recopie le texte fidèlement, sans corriger ni compléter, et sans résoudre l'épreuve.
- Écris les formules mathématiques, physiques ou chimiques en LaTeX entre signes dollar : $\\frac{a}{b}$, $x^2$, $\\vec{F}$.
- Sépare les paragraphes par une ligne vide.
- Ignore l'en-tête administratif (établissement, date, durée, coefficient) sauf s'il donne le titre.
- Si un passage est illisible, écris [illisible]."""


def _image_pour_analyse(fichier) -> Image.Image:
    image = Image.open(fichier)
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((COTE_MAX_ANALYSE, COTE_MAX_ANALYSE))
    return image


def _base64_jpeg(image: Image.Image) -> str:
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=85)
    return base64.b64encode(tampon.getvalue()).decode("ascii")


def nettoyer_figure(image: Image.Image) -> Image.Image:
    """Schéma plus propre : niveaux de gris, contraste étiré, fond blanchi,
    netteté renforcée, agrandi s'il est petit."""
    gris = ImageOps.autocontrast(image.convert("L"), cutoff=2)
    # Fond (papier) ramené au blanc, traits renforcés vers le noir.
    gris = gris.point(lambda p: 255 if p > 200 else max(0, int(p * 0.8)))
    if max(gris.size) < 900:
        facteur = 900 / max(gris.size)
        gris = gris.resize((int(gris.width * facteur), int(gris.height * facteur)), Image.LANCZOS)
    return gris.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=2))


def _decouper_figures(images, figures, request) -> dict:
    """{numero: url} des schémas découpés, nettoyés et enregistrés."""
    urls = {}
    for f in figures:
        try:
            image = images[int(f["photo"]) - 1]
        except (IndexError, ValueError, TypeError):
            continue
        x0, x1 = sorted((max(0, min(1000, f["x0"])), max(0, min(1000, f["x1"]))))
        y0, y1 = sorted((max(0, min(1000, f["y0"])), max(0, min(1000, f["y1"]))))
        if x1 - x0 < 20 or y1 - y0 < 20:
            continue
        boite = (image.width * x0 // 1000, image.height * y0 // 1000, image.width * x1 // 1000, image.height * y1 // 1000)
        figure = nettoyer_figure(image.crop(boite))
        tampon = io.BytesIO()
        figure.save(tampon, format="PNG", optimize=True)
        chemin = default_storage.save(f"epreuves_import/{uuid.uuid4().hex}.png", ContentFile(tampon.getvalue()))
        url = default_storage.url(chemin)
        urls[f["numero"]] = request.build_absolute_uri(url) if url.startswith("/") else url
    return urls


_LATEX = re.compile(r"\$(.+?)\$", re.S)
_FIGURE = re.compile(r"\[\[FIGURE\s+(\d+)\]\]")


def texte_vers_html(texte: str, figures_urls: dict, legendes: dict) -> str:
    """Texte transcrit → HTML de l'éditeur Yéki (paragraphes, formules
    `yk-formula`, schémas `yk-image`)."""
    paragraphes = [p.strip() for p in re.split(r"\n\s*\n", texte or "") if p.strip()]
    sortie = []
    for p in paragraphes:
        morceaux = []
        position = 0
        for m in _LATEX.finditer(p):
            morceaux.append(html.escape(p[position : m.start()]))
            latex = html.escape(m.group(1).strip(), quote=True)
            morceaux.append(f'<span class="yk-formula" data-latex="{latex}">{latex}</span>')
            position = m.end()
        morceaux.append(html.escape(p[position:]))
        contenu = "".join(morceaux).replace("\n", "<br>")

        def figure(m):
            n = int(m.group(1))
            url = figures_urls.get(n)
            if not url:
                return ""
            alt = html.escape(legendes.get(n) or f"Figure {n}", quote=True)
            return f'</p><p><img class="yk-image" src="{html.escape(url, quote=True)}" alt="{alt}"></p><p>'

        contenu = _FIGURE.sub(figure, contenu)
        sortie.append(f"<p>{contenu}</p>".replace("<p></p>", ""))
    return "".join(sortie)


class AnalyseImpossible(Exception):
    pass


def analyser_photos(fichiers, request) -> dict:
    """
    Lit les photos d'une épreuve et renvoie le brouillon structuré :
    {type_document, titre, enonces: [{contenu_html, questions: [{texte_html,
    choix: [...], points}]}], nb_figures}.
    """
    if not ANTHROPIC_API_KEY:
        raise AnalyseImpossible("La lecture des photos n'est pas configurée sur le serveur.")
    if not fichiers:
        raise AnalyseImpossible("Ajoutez au moins une photo de l'épreuve.")
    if len(fichiers) > PHOTOS_MAX:
        raise AnalyseImpossible(f"{PHOTOS_MAX} photos au plus par épreuve.")
    try:
        images = [_image_pour_analyse(f) for f in fichiers]
    except Exception as exc:
        raise AnalyseImpossible("Une des photos n'a pas pu être lue (format non reconnu).") from exc

    contenu = []
    for i, image in enumerate(images, start=1):
        contenu.append({"type": "text", "text": f"Photo {i} :"})
        contenu.append(
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _base64_jpeg(image)}}
        )
    contenu.append({"type": "text", "text": _CONSIGNE})

    modele = modele_ia()
    try:
        reponse = _client_claude().with_options(timeout=180.0).messages.create(
            model=modele,
            max_tokens=TOKENS_SORTIE_MAX,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": _SCHEMA}},
            messages=[{"role": "user", "content": contenu}],
        )
    except Exception as exc:
        logger.exception("Import d'épreuve : appel Claude en échec")
        raise AnalyseImpossible("La lecture des photos a échoué. Réessayez dans un instant.") from exc

    usage = getattr(reponse, "usage", None)
    logger.info(
        "Import d'épreuve (offert par Yéki) : %s photo(s), %s/%s tokens, modèle %s",
        len(images),
        getattr(usage, "input_tokens", 0),
        getattr(usage, "output_tokens", 0),
        getattr(reponse, "model", modele),
    )
    if reponse.stop_reason == "refusal":
        raise AnalyseImpossible("Ces photos n'ont pas pu être analysées.")
    texte = "".join(b.text for b in reponse.content if getattr(b, "type", "") == "text").strip()
    try:
        donnees = json.loads(texte)
    except json.JSONDecodeError as exc:
        logger.warning("Import d'épreuve : réponse illisible (stop=%s)", reponse.stop_reason)
        raise AnalyseImpossible("L'épreuve est trop longue ou illisible : essayez avec moins de photos.") from exc

    figures = donnees.get("figures") or []
    urls = _decouper_figures(images, figures, request)
    legendes = {f.get("numero"): f.get("legende", "") for f in figures}

    enonces = []
    for e in donnees.get("enonces") or []:
        questions = [
            {
                "texte_html": texte_vers_html(q.get("texte", ""), urls, legendes),
                "choix": [c.strip() for c in q.get("choix") or [] if c and c.strip()],
                "points": q.get("points") or 0,
            }
            for q in e.get("questions") or []
            if (q.get("texte") or "").strip()
        ]
        contenu_html = texte_vers_html(e.get("texte", ""), urls, legendes)
        if contenu_html or questions:
            enonces.append({"contenu_html": contenu_html, "questions": questions})
    if not enonces:
        raise AnalyseImpossible("Aucune question n'a été trouvée sur ces photos.")
    type_document = donnees.get("type_document")
    return {
        "type_document": type_document if type_document in ("exercice", "epreuve") else "epreuve",
        "titre": (donnees.get("titre") or "").strip(),
        "enonces": enonces,
        "nb_figures": len(urls),
    }
