"""Fonctions d'envoi de messages via l'API WhatsApp Cloud de Meta."""

import logging
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import requests
from dotenv import load_dotenv

_BACKEND_DIR = Path(__file__).resolve().parent
_ENV_PATH = _BACKEND_DIR.parent / "credentials" / ".env"
_DEFAULT_API_VERSION = "v19.0"
_REQUEST_TIMEOUT_SECONDS = 30

load_dotenv(_ENV_PATH)

logger = logging.getLogger(__name__)


def _get_api_configuration() -> tuple[str, str]:
    """Construit l'URL de l'API et retourne celle-ci avec le jeton."""
    token = os.getenv("WHATSAPP_API_TOKEN", "").strip()
    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    api_version = os.getenv("WHATSAPP_API_VERSION", _DEFAULT_API_VERSION).strip()

    if not token or "A_REMPLIR" in token:
        raise ValueError("WHATSAPP_API_TOKEN doit être renseigné dans credentials/.env.")
    if not phone_number_id or "A_REMPLIR" in phone_number_id:
        raise ValueError(
            "WHATSAPP_PHONE_NUMBER_ID doit être renseigné dans credentials/.env."
        )
    if not api_version:
        api_version = _DEFAULT_API_VERSION

    endpoint = (
        f"https://graph.facebook.com/{api_version}/"
        f"{phone_number_id}/messages"
    )
    return token, endpoint


def format_phone_number(telephone: str) -> str:
    """Supprime les séparateurs et retourne un numéro international composé de chiffres."""
    numero = re.sub(r"[\s()+-]", "", telephone)
    if not numero.isdigit():
        raise ValueError(
            "Le numéro doit contenir uniquement des chiffres, "
            "avec l'indicatif international."
        )
    return numero


def _send_payload(telephone: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Envoie un payload WhatsApp et transforme les erreurs en résultat explicite."""
    try:
        token, endpoint = _get_api_configuration()
        numero = format_phone_number(telephone)
    except ValueError as exc:
        logger.error("%s", exc)
        return {"success": False, "response": {"error": str(exc)}}

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload["to"] = numero

    try:
        response = requests.post(
            endpoint,
            headers=headers,
            json=payload,
            timeout=_REQUEST_TIMEOUT_SECONDS,
        )
    except requests.exceptions.RequestException as exc:
        error = f"Erreur réseau lors de l'appel à l'API WhatsApp : {exc}"
        logger.error("%s", error)
        return {"success": False, "response": {"error": error}}

    try:
        response_data: Any = response.json()
    except ValueError:
        response_data = response.text

    if not response.ok:
        meta_error = (
            response_data.get("error")
            if isinstance(response_data, dict)
            else None
        )
        if isinstance(meta_error, dict) and meta_error.get("message"):
            error_message = str(meta_error["message"])
        elif isinstance(response_data, str) and response_data:
            error_message = response_data
        else:
            error_message = (
                f"Échec de l'API WhatsApp (HTTP {response.status_code})."
            )
        logger.error("%s", error_message)
        return {"success": False, "response": response_data}

    return {"success": True, "response": response_data}


def send_text_message(telephone: str, message_text: str) -> dict[str, Any]:
    """Envoie un message texte à un numéro WhatsApp."""
    if not message_text:
        return {
            "success": False,
            "response": {"error": "Le texte du message ne peut pas être vide."},
        }

    payload = {
        "messaging_product": "whatsapp",
        "type": "text",
        "text": {"body": message_text},
    }
    return _send_payload(telephone, payload)


def _upload_media_to_meta(source: str, expected_kind: str) -> str:
    """Télécharge ou lit un média puis l'envoie à l'endpoint Meta /media."""
    media_kind = expected_kind.strip().lower()
    if media_kind not in {"pdf", "image", "video"}:
        raise ValueError(f"Type de média non pris en charge : {expected_kind!r}.")

    content_type = ""
    if source.lower().startswith(("http://", "https://")):
        download_response = requests.get(
            source,
            timeout=_REQUEST_TIMEOUT_SECONDS,
        )
        download_response.raise_for_status()
        file_data = download_response.content
        download_url = getattr(download_response, "url", source)
        filename = Path(unquote(urlparse(download_url).path)).name
        content_type = (
            getattr(download_response, "headers", {})
            .get("Content-Type", "")
            .split(";", maxsplit=1)[0]
            .strip()
            .lower()
        )
        file_suffix = Path(filename).suffix.lower()
    else:
        file_path = Path(source)
        file_data = file_path.read_bytes()
        filename = file_path.name
        file_suffix = file_path.suffix.lower()

    if media_kind == "pdf":
        mime_type = "application/pdf"
    elif media_kind == "video":
        mime_type = "video/mp4"
    else:
        image_mime_types = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
        }
        signature_mime_type = (
            "image/png"
            if file_data.startswith(b"\x89PNG\r\n\x1a\n")
            else "image/jpeg"
            if file_data.startswith(b"\xff\xd8\xff")
            else None
        )
        mime_type = (
            content_type
            if content_type in {"image/jpeg", "image/png"}
            else signature_mime_type or image_mime_types.get(file_suffix)
        )
        if mime_type is None:
            raise ValueError(
                "Le type d'image doit être identifiable comme JPEG ou PNG."
            )

    if not filename:
        filename = {
            "pdf": "document.pdf",
            "image": "image.png" if mime_type == "image/png" else "image.jpg",
            "video": "video.mp4",
        }[media_kind]

    token, messages_endpoint = _get_api_configuration()
    media_endpoint = f"{messages_endpoint.rsplit('/', maxsplit=1)[0]}/media"
    response = requests.post(
        media_endpoint,
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (filename, file_data, mime_type)},
        data={"messaging_product": "whatsapp"},
        timeout=_REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    response_data = response.json()
    media_id = response_data.get("id") if isinstance(response_data, dict) else None
    if not isinstance(media_id, str) or not media_id:
        raise ValueError("La réponse de l'upload Meta ne contient pas d'identifiant.")
    return media_id


def send_media_message(to: str, msg_type: str, content: str) -> dict[str, Any]:
    """Envoie un message texte, un lien ou un média via l'API WhatsApp Cloud."""
    normalized_type = msg_type.strip().lower()
    if not content.strip():
        return {
            "success": False,
            "response": {"error": "Le contenu du message ne peut pas être vide."},
        }

    upload_kind: str | None = None
    if normalized_type == "texte":
        message_type = "text"
        message_content = {"body": content}
    elif normalized_type == "lien":
        message_type = "text"
        message_content = {"body": content, "preview_url": True}
    elif normalized_type == "pdf":
        message_type = "document"
        upload_kind = "pdf"
        message_content = {"filename": "document.pdf"}
    elif normalized_type == "image":
        message_type = "image"
        upload_kind = "image"
        message_content = {}
    elif normalized_type == "video":
        message_type = "video"
        upload_kind = "video"
        message_content = {}
    else:
        return {
            "success": False,
            "response": {"error": f"Type de message non pris en charge : {msg_type!r}."},
        }

    if upload_kind is not None:
        try:
            media_id = _upload_media_to_meta(content, upload_kind)
        except (
            OSError,
            ValueError,
            requests.exceptions.RequestException,
        ) as exc:
            error = f"Impossible de téléverser le média vers Meta : {exc}"
            logger.error("%s", error)
            return {"success": False, "response": {"error": error}}
        message_content["id"] = media_id

    payload = {
        "messaging_product": "whatsapp",
        "type": message_type,
        message_type: message_content,
    }
    return _send_payload(to, payload)


def send_template_message(
    telephone: str,
    template_name: str,
    language_code: str = "fr",
    components: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Envoie un modèle WhatsApp approuvé par Meta."""
    if not template_name:
        return {
            "success": False,
            "response": {"error": "Le nom du modèle ne peut pas être vide."},
        }

    template: dict[str, Any] = {
        "name": template_name,
        "language": {"code": language_code},
    }
    if components is not None:
        template["components"] = components

    payload = {
        "messaging_product": "whatsapp",
        "type": "template",
        "template": template,
    }
    return _send_payload(telephone, payload)


if __name__ == "__main__":
    TEST_PHONE = "A_REMPLIR_NUMERO_TEST"
    configured_token = os.getenv("WHATSAPP_API_TOKEN", "").strip()

    if not configured_token or "A_REMPLIR" in configured_token:
        print(
            "Renseignez WHATSAPP_API_TOKEN dans credentials/.env "
            "avant de lancer le test."
        )
    elif not TEST_PHONE or "A_REMPLIR" in TEST_PHONE:
        print("Renseignez TEST_PHONE avec un numéro WhatsApp de test.")
    else:
        result = send_template_message(
            TEST_PHONE,
            template_name="hello_world",
            language_code="en_US",
        )
        print(result)
