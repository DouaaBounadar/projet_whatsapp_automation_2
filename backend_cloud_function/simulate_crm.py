"""Simulateur dynamique de dataset CRM et d'envoi WhatsApp multimédia en continu."""

from __future__ import annotations

import argparse
import json
import logging
import random
import sys
import time
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from rules_engine import process_all_clients
from sheets_api import get_all_clients, get_worksheet

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

DEMO_PHONE = "212707364974"
HEADERS = ["Nom_Client", "Telephone", "Type_Message", "Message", "Statut", "Date_Envoi"]
MAX_DEMO_ROWS = 15

LOCAL_VIDEOS = [
    r"C:\Users\douaa\Desktop\UurworldmediaProjects\projet_whatsapp_automation 2\projet_whatsapp_automation\test video3.mp4",
    r"C:\Users\douaa\Desktop\UurworldmediaProjects\projet_whatsapp_automation 2\projet_whatsapp_automation\test video2.mp4",
    r"C:\Users\douaa\Desktop\UurworldmediaProjects\projet_whatsapp_automation 2\projet_whatsapp_automation\test video.mp4",
]

SAMPLE_TEXTS = [
    "Bonjour, voici notre offre commerciale exclusive de la semaine !",
    "Merci pour votre intérêt. Souhaitez-vous planifier un appel de 10 minutes ?",
    "Nouveau tarif disponible sur nos packs entreprises ce mois-ci.",
]

SAMPLE_LINKS = [
    "Découvrez notre catalogue en ligne : https://www.w3.org/",
    "Consultez notre documentation produit : https://www.python.org/",
]

SAMPLE_PDFS = [
    "https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf",
]

SAMPLE_IMAGES = [
    "https://www.w3.org/Icons/w3c_home.png",
]


def _generate_random_payload() -> tuple[str, str]:
    """Génère aléatoirement un type de message et son contenu (parfois vide)."""
    if random.random() < 0.15:
        return "texte", ""

    msg_type = random.choice(["texte", "lien", "pdf", "image", "video"])
    if msg_type == "texte":
        return msg_type, random.choice(SAMPLE_TEXTS)
    if msg_type == "lien":
        return msg_type, random.choice(SAMPLE_LINKS)
    if msg_type == "pdf":
        return msg_type, random.choice(SAMPLE_PDFS)
    if msg_type == "image":
        return msg_type, random.choice(SAMPLE_IMAGES)
    return "video", random.choice(LOCAL_VIDEOS)


def reset_demo_sheet() -> None:
    """Réinitialise le Google Sheet avec les 6 colonnes et les 6 cas de démonstration."""
    worksheet = get_worksheet()
    worksheet.clear()
    worksheet.append_row(HEADERS, value_input_option="RAW")

    demo_rows = [
        [
            "Client Test Texte",
            DEMO_PHONE,
            "texte",
            "Bonjour, voici notre offre commerciale du mois !",
            "À_Envoyer",
            "",
        ],
        [
            "Client Test Lien",
            DEMO_PHONE,
            "lien",
            "Découvrez notre catalogue en ligne : https://www.w3.org/",
            "À_Envoyer",
            "",
        ],
        [
            "Client Test PDF",
            DEMO_PHONE,
            "pdf",
            "https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf",
            "À_Envoyer",
            "",
        ],
        [
            "Client Test Image",
            DEMO_PHONE,
            "image",
            "https://www.w3.org/Icons/w3c_home.png",
            "À_Envoyer",
            "",
        ],
        [
            "Client Test Vidéo",
            DEMO_PHONE,
            "video",
            LOCAL_VIDEOS[0],
            "À_Envoyer",
            "",
        ],
        [
            "Client Ligne Vide",
            DEMO_PHONE,
            "texte",
            "",
            "À_Envoyer",
            "",
        ],
    ]
    worksheet.append_rows(demo_rows, value_input_option="RAW")
    logger.info("Feuille réinitialisée avec %d lignes de démonstration.", len(demo_rows))


def _trim_old_sent_rows(worksheet: Any, clients: list[dict[str, Any]]) -> None:
    """Supprime les plus anciennes lignes déjà envoyées si le tableau dépasse MAX_DEMO_ROWS."""
    if len(clients) < MAX_DEMO_ROWS:
        return

    sent_rows = [
        c for c in clients if str(c.get("Statut") or "").strip() == "Déjà_Envoyé"
    ]
    if sent_rows:
        oldest_row = int(sent_rows[0]["row_index"])
        worksheet.delete_rows(oldest_row)
        logger.info("Nettoyage : suppression de l'ancienne ligne %d.", oldest_row)


def _mutate_existing_row(worksheet: Any, clients: list[dict[str, Any]]) -> None:
    """Repasse aléatoirement une ligne Déjà_Envoyé en À_Envoyer avec un nouveau contenu."""
    sent_rows = [
        c for c in clients if str(c.get("Statut") or "").strip() == "Déjà_Envoyé"
    ]
    if not sent_rows or random.random() > 0.6:
        return

    target = random.choice(sent_rows)
    row_index = int(target["row_index"])
    new_type, new_message = _generate_random_payload()

    headers = worksheet.row_values(1)
    col_map = {name.strip(): idx + 1 for idx, name in enumerate(headers)}

    updates = {
        "Type_Message": new_type,
        "Message": new_message,
        "Statut": "À_Envoyer",
        "Date_Envoi": "",
    }
    for col_name, value in updates.items():
        if col_name in col_map:
            worksheet.update_cell(row_index, col_map[col_name], value)

    logger.info(
        "Mise à jour ligne %d (%s) -> Statut='À_Envoyer' | Type='%s'",
        row_index,
        target.get("Nom_Client", "Client"),
        new_type,
    )


def _add_random_message(clients: list[dict[str, Any]], counter: int) -> bool:
    """Ajoute un nouveau client simulé dans Google Sheets."""
    worksheet = get_worksheet()
    _trim_old_sent_rows(worksheet, clients)

    msg_type, content = _generate_random_payload()
    client_name = f"Client Simulé #{counter}"
    new_row = [client_name, DEMO_PHONE, msg_type, content, "À_Envoyer", ""]
    worksheet.append_row(new_row, value_input_option="RAW")

    logger.info(
        "Nouveau client ajouté : %s | Type='%s' | Message=%s",
        client_name,
        msg_type,
        content if content else "<VIDE>",
    )
    return True


def run_continuous_simulation(interval: int) -> None:
    """Modifie dynamiquement le dataset et déclenche l'envoi WhatsApp jusqu'à Ctrl+C."""
    logger.info(
        "Démarrage de la simulation continue (intervalle : %ds). Appuyez sur Ctrl+C pour arrêter.",
        interval,
    )
    cycle = 0
    try:
        while True:
            cycle += 1
            print(f"\n--- Cycle de simulation #{cycle} ---")
            clients = get_all_clients()

            _mutate_existing_row(get_worksheet(), clients)
            _add_random_message(clients, cycle)

            stats = process_all_clients()
            print("Résultat envoi WhatsApp :")
            print(json.dumps(stats, ensure_ascii=False, indent=2))

            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nSimulation arrêtée proprement par l'utilisateur (Ctrl+C).")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Simulateur CRM dynamique pour l'envoi WhatsApp multimédia."
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Réinitialise le Google Sheet avec les 6 lignes de démonstration.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=15,
        help="Délai en secondes entre deux cycles de modification et d'envoi (défaut : 15s).",
    )
    args = parser.parse_args()

    if args.reset:
        reset_demo_sheet()
        return

    run_continuous_simulation(max(5, args.interval))


if __name__ == "__main__":
    main()