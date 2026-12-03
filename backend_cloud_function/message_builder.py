"""Générateur déterministe de salutations et d'introductions contextuelles (sans LLM)."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlparse

KEYWORD_INTROS: list[tuple[tuple[str, ...], str]] = [
    (("catalogue", "brochure", "collection"), "ci-joint notre nouveau catalogue"),
    (("devis", "tarif", "tarifs", "prix"), "ci-joint notre proposition tarifaire"),
    (("facture", "recu", "paiement"), "ci-joint votre facture"),
    (("promo", "promotion", "reduction", "remise", "offre"), "découvrez notre offre spéciale du moment"),
    (("demo", "demonstration", "presentation", "tutoriel"), "découvrez notre présentation en détail"),
]

DEFAULT_MEDIA_INTROS: dict[str, str] = {
    "pdf": "vous trouverez ci-joint notre document",
    "image": "voici un visuel que nous souhaitions partager avec vous",
    "video": "découvrez cette vidéo que nous avons préparée pour vous",
    "lien": "voici le lien que nous souhaitions partager avec vous",
}


def _strip_accents(text: str) -> str:
    """Supprime les accents pour fiabiliser la détection des mots-clés."""
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def _extract_searchable_text(raw_content: str) -> str:
    """Nettoie le texte, l'URL ou le nom de fichier en mots simples sans accents."""
    text = raw_content.strip()
    url_match = re.search(r"https?://\S+", text)
    if url_match:
        url = url_match.group(0)
        parsed = urlparse(url)
        label_part = text.replace(url, " ")
        combined = f"{label_part} {parsed.netloc} {unquote(parsed.path)}"
    elif text.lower().startswith(("http://", "https://")):
        parsed = urlparse(text)
        combined = f"{parsed.netloc} {unquote(parsed.path)}"
    else:
        combined = Path(text).stem

    cleaned = re.sub(r"[-_./:\\]+", " ", combined).lower()
    return _strip_accents(cleaned)


def _detect_context_phrase(msg_type: str, raw_content: str) -> str:
    """Déduit l'introduction adaptée selon les mots-clés ou le type de média."""
    searchable = _extract_searchable_text(raw_content)
    for keywords, phrase in KEYWORD_INTROS:
        if any(kw in searchable for kw in keywords):
            return phrase[0].upper() + phrase[1:] + "."

    fallback = DEFAULT_MEDIA_INTROS.get(msg_type, "voici les informations demandées")
    return fallback[0].upper() + fallback[1:] + "."


def build_personalized_payload(
    nom_client: str, msg_type: str, raw_content: str
) -> tuple[str, str]:
    """
    Retourne (contenu_a_envoyer, caption_media).
    - Pour 'texte' et 'lien' : retourne (message_complet, "").
    - Pour 'pdf', 'image', 'video' : retourne (chemin_ou_url_intact, salutation_et_intro).
    """
    clean_name = (nom_client or "").strip()
    greeting = (
        f"Bonjour {clean_name}, j'espère que vous allez bien."
        if clean_name
        else "Bonjour, j'espère que vous allez bien."
    )
    content = raw_content.strip()

    if msg_type == "texte":
        cleaned_body = re.sub(
            r"^(bonjour|bonsoir|salut)\s*[,!.:-]?\s*", "", content, flags=re.IGNORECASE
        )
        if cleaned_body:
            cleaned_body = cleaned_body[0].upper() + cleaned_body[1:]
        return f"{greeting} {cleaned_body}".strip(), ""

    intro = _detect_context_phrase(msg_type, content)

    if msg_type == "lien":
        url_match = re.search(r"https?://\S+", content)
        clean_url = url_match.group(0) if url_match else content
        intro_without_dot = intro.rstrip(".")
        return f"{greeting} {intro_without_dot} : {clean_url}", ""

    return content, f"{greeting} {intro}"