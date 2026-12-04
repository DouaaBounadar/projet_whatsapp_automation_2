"""Client WhatsApp Cloud API (texte, lien, upload média local/URL et légendes)."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import requests

from config import get_secret

logger = logging.getLogger(__name__)

GRAPH_API_VERSION = "v19.0"
_GOOGLE_DRIVE_HTML_ERROR = (
    "Google Drive a renvoyé une page HTML au lieu du fichier "
    "(vérifiez que le fichier est bien partagé en accès public "
    "'Tous les utilisateurs disposant du lien')."
)
_MEDIA_UPLOAD_DETAILS = {
    "video": ("video.mp4", "video/mp4"),
    "image": ("image.jpg", "image/jpeg"),
    "document": ("Document_Commercial.pdf", "application/pdf"),
    "pdf": ("Document_Commercial.pdf", "application/pdf"),
}


def _get_credentials() -> tuple[str, str]:
    """Charge le jeton Meta et l'ID du numéro expéditeur depuis l'environnement."""
    token = (get_secret("WHATSAPP_API_TOKEN") or "").strip()
    phone_number_id = (get_secret("WHATSAPP_PHONE_NUMBER_ID") or "").strip()
    if not token or not phone_number_id:
        raise ValueError(
            "WHATSAPP_API_TOKEN ou WHATSAPP_PHONE_NUMBER_ID est absent de "
            "credentials/.env ou des secrets Streamlit."
        )
    return token, phone_number_id


def convert_google_drive_url(url: str) -> str:
    """Convertit un lien d'aperçu Drive en URL de téléchargement direct."""
    match = re.search(
        r"https?://drive\.google\.com/file/d/([A-Za-z0-9_-]+)(?:/|$|\?)",
        url,
        flags=re.IGNORECASE,
    )
    if not match:
        return url
    file_id = match.group(1)
    return (
        "https://drive.usercontent.google.com/download"
        f"?id={file_id}&export=download&confirm=t"
    )


def _normalize_phone(phone: str) -> str:
    """Nettoie le numéro de téléphone au format international sans '+' ni espaces."""
    return re.sub(r"\D+", "", str(phone or ""))


def _upload_media_to_meta(
    source: str, msg_type: str, token: str, phone_number_id: str
) -> str:
    """Téléverse un fichier local ou distant vers Meta /media."""
    cleaned_source = source.strip().strip('"').strip("'")
    media_type = "document" if msg_type == "pdf" else msg_type
    try:
        filename, mime_type = _MEDIA_UPLOAD_DETAILS[media_type]
    except KeyError as exc:
        raise ValueError(f"Type de média non supporté : {msg_type}") from exc

    if cleaned_source.lower().startswith(("http://", "https://")):
        media_url = convert_google_drive_url(cleaned_source)
        resp = requests.get(
            media_url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
        )
        resp.raise_for_status()
        file_bytes = resp.content
        content_type = resp.headers.get("Content-Type", "")
        html_prefix = file_bytes.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
        is_html_response = content_type.strip().lower().startswith("text/html")
        is_html_content = html_prefix.startswith((b"<!doctype", b"<html"))
        if is_html_response or is_html_content:
            raise RuntimeError(_GOOGLE_DRIVE_HTML_ERROR)
    else:
        file_path = Path(cleaned_source)
        if not file_path.exists():
            raise FileNotFoundError(f"Fichier média introuvable : {cleaned_source}")
        file_bytes = file_path.read_bytes()

    upload_url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{phone_number_id}/media"
    headers = {"Authorization": f"Bearer {token}"}
    data = {"messaging_product": "whatsapp", "type": mime_type}
    files = {"file": (filename, file_bytes, mime_type)}

    upload_resp = requests.post(
        upload_url, headers=headers, data=data, files=files, timeout=60
    )
    if upload_resp.status_code != 200:
        raise RuntimeError(
            f"Échec Meta /media (HTTP {upload_resp.status_code}) : "
            f"{upload_resp.text}"
        )
    media_id = upload_resp.json().get("id")
    if not media_id:
        raise RuntimeError(f"Réponse Meta /media sans identifiant : {upload_resp.text}")

    return str(media_id)


def send_media_message(
    to: str, msg_type: str, content: str, caption: str = ""
) -> dict[str, Any]:
    """Envoie un message texte, lien, PDF, image ou vidéo via WhatsApp Cloud API."""
    token, phone_number_id = _get_credentials()
    clean_to = _normalize_phone(to)
    normalized_type = (msg_type or "texte").strip().lower()
    if normalized_type == "document":
        normalized_type = "pdf"
    messages_url = (
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/{phone_number_id}/messages"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    if normalized_type in {"texte", "lien"}:
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "to": clean_to,
            "type": "text",
            "text": {
                "preview_url": normalized_type == "lien",
                "body": content,
            },
        }
    elif normalized_type in {"pdf", "image", "video"}:
        try:
            media_id = _upload_media_to_meta(
                content, normalized_type, token, phone_number_id
            )
        except Exception as exc:
            err_msg = f"Impossible de téléverser le média vers Meta : {exc}"
            logger.error("%s", err_msg)
            return {"success": False, "response": {"error": err_msg}}

        wa_media_type = "document" if normalized_type == "pdf" else normalized_type
        media_payload: dict[str, Any] = {"id": media_id}
        if wa_media_type == "document":
            media_payload["filename"] = "Document_Commercial.pdf"
        if caption:
            media_payload["caption"] = caption

        payload = {
            "messaging_product": "whatsapp",
            "to": clean_to,
            "type": wa_media_type,
            wa_media_type: media_payload,
        }
    else:
        return {
            "success": False,
            "response": {"error": f"Type de message non supporté : {normalized_type}"},
        }

    response = requests.post(messages_url, headers=headers, json=payload, timeout=30)
    try:
        response_data = response.json()
    except ValueError:
        response_data = {"raw": response.text}

    if response.ok:
        return {"success": True, "response": response_data}

    logger.error("Échec API WhatsApp (%s) : %s", response.status_code, response_data)
    return {"success": False, "response": response_data}


def send_link_message(phone: str, text: str, link_url: str) -> dict[str, Any]:
    """Envoie un texte personnalisé avec un aperçu de lien web WhatsApp."""
    clean_link = link_url.strip()
    if not clean_link:
        raise ValueError("L'URL du lien WhatsApp ne peut pas être vide.")

    token, phone_number_id = _get_credentials()
    messages_url = (
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/{phone_number_id}/messages"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    clean_text = text.strip()
    body = f"{clean_text}\n{clean_link}" if clean_text else clean_link
    payload = {
        "messaging_product": "whatsapp",
        "to": _normalize_phone(phone),
        "type": "text",
        "text": {
            "preview_url": True,
            "body": body,
        },
    }

    response = requests.post(messages_url, headers=headers, json=payload, timeout=30)
    try:
        response_data = response.json()
    except ValueError:
        response_data = {"raw": response.text}

    if response.ok:
        return {"success": True, "response": response_data}

    logger.error("Échec API WhatsApp (%s) : %s", response.status_code, response_data)
    return {"success": False, "response": response_data}


def send_template_message(
    to: str, template_name: str, language_code: str = "fr"
) -> dict[str, Any]:
    """Envoie un modèle WhatsApp approuvé (campagnes promotionnelles)."""
    token, phone_number_id = _get_credentials()
    clean_to = _normalize_phone(to)
    messages_url = (
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/{phone_number_id}/messages"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": clean_to,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language_code},
        },
    }

    response = requests.post(messages_url, headers=headers, json=payload, timeout=30)
    try:
        response_data = response.json()
    except ValueError:
        response_data = {"raw": response.text}

    return {"success": response.ok, "response": response_data}