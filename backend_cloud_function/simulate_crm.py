"""Simulateur de dataset de messages pour la démonstration WhatsApp."""

import argparse
import random
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

load_dotenv(PROJECT_ROOT / "credentials" / ".env")

from sheets_api import get_all_clients, get_worksheet  # noqa: E402

DEMO_PHONE = "212707364974"
LOOP_INTERVAL_SECONDS = 45
MAX_DEMO_ROWS = 12

DEFAULT_HEADERS = [
    "Nom_Client",
    "Telephone",
    "Type_Message",
    "Message",
    "Statut",
    "Date_Envoi",
]

MESSAGE_EXAMPLES = {
    "texte": "Bonjour, voici notre offre commerciale du mois !",
    "lien": "Découvrez notre catalogue en ligne : https://www.w3.org/",
    "pdf": (
        "https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf"
    ),
    "image": "https://www.w3schools.com/css/img_5terre.jpg",
    "video": "https://www.w3schools.com/html/mov_bbb.mp4",
}

DEMO_CLIENTS = [
    {
        "Nom_Client": "Client Test Texte",
        "Type_Message": "texte",
        "Message": "Bonjour, voici notre offre commerciale du mois !",
        "Statut": "À_Envoyer",
    },
    {
        "Nom_Client": "Client Test Lien",
        "Type_Message": "lien",
        "Message": "Découvrez notre catalogue en ligne : https://www.w3.org/",
        "Statut": "À_Envoyer",
    },
    {
        "Nom_Client": "Client Test PDF",
        "Type_Message": "pdf",
        "Message": (
            "https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf"
        ),
        "Statut": "À_Envoyer",
    },
    {
        "Nom_Client": "Client Test Image",
        "Type_Message": "image",
        "Message": "https://www.w3schools.com/css/img_5terre.jpg",
        "Statut": "À_Envoyer",
    },
    {
        "Nom_Client": "Client Test Vidéo",
        "Type_Message": "video",
        "Message": "https://www.w3schools.com/html/mov_bbb.mp4",
        "Statut": "À_Envoyer",
    },
    {
        "Nom_Client": "Client Ligne Vide",
        "Type_Message": "texte",
        "Message": "",
        "Statut": "À_Envoyer",
    },
]


def _log(message: str) -> None:
    timestamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{timestamp}] {message}", flush=True)


def _build_row(headers: list[str], data: dict[str, Any]) -> list[Any]:
    return [data.get(column, "") for column in headers]


def reset_demo_sheet() -> None:
    """Réinitialise la feuille avec cinq médias et une ligne vide de test."""
    worksheet = get_worksheet()
    worksheet.clear()
    worksheet.append_row(DEFAULT_HEADERS, value_input_option="USER_ENTERED")

    rows = [
        _build_row(
            DEFAULT_HEADERS,
            {
                **client,
                "Telephone": DEMO_PHONE,
                "Date_Envoi": "",
            },
        )
        for client in DEMO_CLIENTS
    ]
    worksheet.append_rows(rows, value_input_option="USER_ENTERED")
    _log(f"Feuille réinitialisée avec {len(rows)} lignes de test ({DEMO_PHONE}).")


def _add_random_message(clients: list[dict[str, Any]]) -> bool:
    if len(clients) >= MAX_DEMO_ROWS:
        _log(f"Limite de démonstration atteinte ({MAX_DEMO_ROWS} lignes).")
        return False

    message_type = random.choice(list(MESSAGE_EXAMPLES))
    name = f"Prospect Démo {len(clients) + 1}"
    worksheet = get_worksheet()
    headers = worksheet.row_values(1) or DEFAULT_HEADERS
    row_data = {
        "Nom_Client": name,
        "Telephone": DEMO_PHONE,
        "Type_Message": message_type,
        "Message": MESSAGE_EXAMPLES[message_type],
        "Statut": "À_Envoyer",
        "Date_Envoi": "",
    }
    worksheet.append_row(
        _build_row(headers, row_data),
        value_input_option="USER_ENTERED",
    )
    _log(f"NOUVEAU MESSAGE : {name} ajouté (type {message_type}, statut À_Envoyer).")
    return True


def run_simulation_step() -> None:
    """Ajoute un message aléatoire au dataset si la base n'est pas pleine."""
    clients = get_all_clients()
    if not _add_random_message(clients):
        _log("Aucune nouvelle ligne ajoutée pendant ce cycle.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Simulateur de dataset multimédia pour WhatsApp."
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Réinitialise la feuille avec les six lignes de test.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=LOOP_INTERVAL_SECONDS,
        help="Intervalle en secondes entre deux nouvelles lignes (défaut : 45).",
    )
    args = parser.parse_args()

    if args.reset:
        reset_demo_sheet()
        return

    _log(
        f"Démarrage du simulateur (une nouvelle ligne toutes les {args.interval}s). "
        "Ctrl+C pour arrêter."
    )
    try:
        while True:
            try:
                run_simulation_step()
            except Exception as exc:
                _log(f"Erreur lors de l'ajout d'une ligne : {exc}")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        _log("Arrêt du simulateur.")


if __name__ == "__main__":
    main()
