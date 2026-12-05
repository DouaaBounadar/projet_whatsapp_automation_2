"""Envoi des messages d'un dataset avec un plafond mensuel."""

import logging
import time
from datetime import datetime
from typing import Any

from message_builder import build_personalized_payload
from sheets_api import get_all_clients, update_client
from whatsapp_api import send_link_message, send_media_message, send_template_message

logger = logging.getLogger(__name__)
MAX_MONTHLY_MESSAGES = 1000
_DATE_FORMAT = "%d/%m/%Y %H:%M"


def _record_error(errors: list[str], row_index: Any, message: str) -> None:
    detail = f"Ligne {row_index}: {message}"
    errors.append(detail)
    logger.error("%s", detail)


def process_all_clients(only_row_index: int | None = None) -> dict[str, Any]:
    """Envoie les messages à envoyer sans dépasser le quota mensuel."""
    stats: dict[str, Any] = {
        "analyses": 0,
        "envoyes": 0,
        "ignores_vides": 0,
        "quota_mensuel_utilise": 0,
        "erreurs": [],
    }
    clients = get_all_clients()
    now = datetime.now()
    quota_comptable = True

    for client in clients:
        if str(client.get("Statut") or "").strip() != "Déjà_Envoyé":
            continue

        date_envoi = client.get("Date_Envoi")
        try:
            sent_at = datetime.strptime(str(date_envoi or "").strip(), _DATE_FORMAT)
        except ValueError:
            quota_comptable = False
            _record_error(
                stats["erreurs"],
                client.get("row_index", "?"),
                f"Date_Envoi invalide pour un message déjà envoyé : {date_envoi!r}.",
            )
            continue

        if sent_at.month == now.month and sent_at.year == now.year:
            stats["quota_mensuel_utilise"] += 1

    quota_warning_recorded = False
    if stats["quota_mensuel_utilise"] >= MAX_MONTHLY_MESSAGES:
        stats["erreurs"].append(
            "Le plafond mensuel de 1 000 messages est atteint."
        )
        quota_warning_recorded = True

    for client in clients:
        stats["analyses"] += 1
        row_index = client.get("row_index", "?")
        if only_row_index is not None and row_index != only_row_index:
            continue
        if str(client.get("Statut") or "").strip() != "À_Envoyer":
            continue

        message = str(client.get("Message") or "")
        type_message = (
            str(client.get("Type_Message") or client.get("type_message") or "texte")
            .strip()
            .lower()
        )
        contexte = str(client.get("Contexte") or "").strip()
        if type_message in {"text", "texte"}:
            if not message.strip() and not contexte:
                stats["ignores_vides"] += 1
                continue
        elif not message.strip():
            stats["ignores_vides"] += 1
            continue

        if not quota_comptable:
            continue

        if stats["quota_mensuel_utilise"] >= MAX_MONTHLY_MESSAGES:
            if not quota_warning_recorded:
                stats["erreurs"].append(
                    "Le plafond mensuel de 1 000 messages est atteint."
                )
                quota_warning_recorded = True
            continue

        telephone = str(client.get("Telephone") or "")
        nom_client = str(client.get("Nom_Client") or "").strip()
        payload_type = (
            "texte"
            if type_message == "text"
            else "pdf" if type_message == "document" else type_message
        )

        try:
            if type_message in {"link", "lien", "url"}:
                if contexte:
                    personalized_text = contexte
                else:
                    personalized_text, _ = build_personalized_payload(
                        nom_client, "texte", "Découvrez notre catalogue."
                    )
                result = send_link_message(
                    telephone,
                    personalized_text,
                    message.strip(),
                )
            elif type_message in {"text", "texte"}:
                if contexte:
                    text_content = contexte
                else:
                    text_content, _ = build_personalized_payload(
                        nom_client, "texte", message
                    )
                result = send_media_message(
                    telephone,
                    "texte",
                    text_content,
                )
            else:
                final_content, default_caption = build_personalized_payload(
                    nom_client, payload_type, message
                )
                caption = contexte or default_caption
                result = send_media_message(
                    telephone, type_message, final_content, caption=caption
                )
        except Exception as exc:
            _record_error(
                stats["erreurs"],
                row_index,
                f"Erreur lors de l'envoi WhatsApp : {exc}",
            )
            continue

        if result.get("success") is not True:
            _record_error(
                stats["erreurs"],
                row_index,
                f"Échec de l'envoi WhatsApp : {result.get('response')!r}.",
            )
            continue

        stats["envoyes"] += 1
        stats["quota_mensuel_utilise"] += 1
        date_envoi = datetime.now().strftime(_DATE_FORMAT)
        try:
            update_client(
                row_index,
                statut="Déjà_Envoyé",
                date_envoi=date_envoi,
            )
        except Exception as exc:
            _record_error(
                stats["erreurs"],
                row_index,
                f"Message envoyé, mais mise à jour du Google Sheet impossible : {exc}",
            )

        if (
            stats["quota_mensuel_utilise"] >= MAX_MONTHLY_MESSAGES
            and not quota_warning_recorded
        ):
            stats["erreurs"].append(
                "Le plafond mensuel de 1 000 messages est atteint."
            )
            quota_warning_recorded = True
        time.sleep(1.5)

    return stats


def send_promo_campaign(
    template_name: str, language_code: str = "fr"
) -> dict[str, int]:
    """Envoie un modèle promotionnel aux clients ayant accepté ou refusé un devis."""
    summary = {"envoyés": 0, "échecs": 0}
    clients = get_all_clients()

    for client in clients:
        if str(client.get("Statut") or "").strip() not in {
            "Devis_Accepté",
            "Devis_Refusé",
        }:
            continue
        try:
            result = send_template_message(
                str(client.get("Telephone") or ""),
                template_name,
                language_code=language_code,
            )
        except Exception as exc:
            summary["échecs"] += 1
            logger.error(
                "Échec de la campagne pour la ligne %s : %s",
                client.get("row_index", "?"),
                exc,
            )
            continue

        if result.get("success") is True:
            summary["envoyés"] += 1
        else:
            summary["échecs"] += 1
            logger.error(
                "Échec de la campagne pour la ligne %s : %r",
                client.get("row_index", "?"),
                result.get("response"),
            )

    return summary