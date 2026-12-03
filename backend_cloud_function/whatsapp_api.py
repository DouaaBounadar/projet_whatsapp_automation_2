"""Client WhatsApp Cloud API (texte, lien, upload média local/URL et légendes)."""

from __future__ import annotations

import logging
import mimetypes
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / "credentials" / ".env"
if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH, override=True)
else:
    load_dotenv(override=True)

GRAPH_API_VERSION = "v19.0"


def _get_credentials() -> tuple[str, str]:
    """Charge le jeton Meta et l'ID du numéro expéditeur depuis l'environnement."""
    if ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=True)
    token = (os.getenv("WHATSAPP_API_TOKEN") or "").strip()
    phone_number_id = (os.getenv("WHATSAPP_PHONE_NUMBER_ID") or "").strip()
    if not token or not phone_number_id:
        raise ValueError(
            "WHATSAPP_API_TOKEN ou WHATSAPP_PHONE_NUMBER_ID manquant dans credentials/.env."
        )
    return token, phone_number_id


def _normalize_phone(phone: str) -> str:
    """Nettoie le numéro de téléphone au format international sans '+' ni espaces."""
    return re.sub(r"\D+", "", str(phone or ""))


def _guess_mime_type(filename: str, msg_type: str, header_ct: str = "") -> str:
    """Détermine un type MIME valide accepté par l'endpoint /media de Meta."""
    clean_header = header_ct.split(";")[0].strip().lower()
    if clean_header and clean_header != "application/octet-stream":
        return clean_header

    guessed, _ = mimetypes.guess_type(filename)
    if guessed:
        return guessed

    defaults = {
        "pdf": "application/pdf",
        "image": "image/jpeg",
        "video": "video/mp4",
    }
    return defaults.get(msg_type, "application/octet-stream")


def _upload_media_to_meta(
    source: str, msg_type: str, token: str, phone_number_id: str
) -> tuple[str, str]:
    """Téléverse un fichier local ou distant vers Meta /media et retourne (media_id, filename)."""
    cleaned_source = source.strip().strip('"').strip("'")

    if cleaned_source.lower().startswith(("http://", "https://")):
        resp = requests.get(
            cleaned_source,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
        )
        resp.raise_for_status()
        parsed_name = Path(urlparse(cleaned_source).path).name
        filename = parsed_name or f"media.{ 'pdf' if msg_type == 'pdf' else 'bin' }"
        file_bytes = resp.content
        mime_type = _guess_mime_type(
            filename, msg_type, resp.headers.get("Content-Type", "")
        )
    else:
        file_path = Path(cleaned_source)
        if not file_path.exists():
            raise FileNotFoundError(f"Fichier média introuvable : {cleaned_source}")
        filename = file_path.name
        file_bytes = file_path.read_bytes()
        mime_type = _guess_mime_type(filename, msg_type)

    upload_url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{phone_number_id}/media"
    headers = {"Authorization": f"Bearer {token}"}
    data = {"messaging_product": "whatsapp", "type": mime_type}
    files = {"file": (filename, file_bytes, mime_type)}

    upload_resp = requests.post(
        upload_url, headers=headers, data=data, files=files, timeout=60
    )
    upload_resp.raise_for_status()
    media_id = upload_resp.json().get("id")
    if not media_id:
        raise RuntimeError(f"Réponse Meta /media sans identifiant : {upload_resp.text}")

    return str(media_id), filename


def send_media_message(
    to: str, msg_type: str, content: str, caption: str = ""
) -> dict[str, Any]:
    """Envoie un message texte, lien, PDF, image ou vidéo via WhatsApp Cloud API."""
    token, phone_number_id = _get_credentials()
    clean_to = _normalize_phone(to)
    normalized_type = (msg_type or "texte").strip().lower()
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
            media_id, filename = _upload_media_to_meta(
                content, normalized_type, token, phone_number_id
            )
        except Exception as exc:
            err_msg = f"Impossible de téléverser le média vers Meta : {exc}"
            logger.error("%s", err_msg)
            return {"success": False, "response": {"error": err_msg}}

        wa_media_type = "document" if normalized_type == "pdf" else normalized_type
        media_payload: dict[str, Any] = {"id": media_id}
        if wa_media_type == "document":
            media_payload["filename"] = filename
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