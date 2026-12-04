"""Simulateur dynamique de dataset CRM et d'envoi WhatsApp multimédia en continu."""

from __future__ import annotations

import argparse
import itertools
import json
import random
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from rules_engine import process_all_clients
from sheets_api import get_all_clients, get_worksheet

DEMO_PHONE = "212707364974"
HEADERS = ["Nom_Client", "Telephone", "Type_Message", "Message", "Statut", "Date_Envoi"]
MAX_DEMO_ROWS = 15
DEMO_MEDIA = [
    (
        "video",
        "https://drive.google.com/file/d/10eD5831SBh4_h3taYuRWGSSwhxj-pbTS/view?usp=sharing",
    ),
    (
        "video",
        "https://drive.google.com/file/d/1iXol3n1hU33elC1wayeH4RBWqO8n0XNz/view?usp=drive_link",
    ),
    (
        "video",
        "https://drive.google.com/file/d/18Qp0KT8O7G3uM0StqbuHQSmqH8LZbYJi/view?usp=drive_link",
    ),
    (
        "image",
        "https://drive.google.com/file/d/1BkHpW-GI0rPFrwkMbhG9F1xlfCgU0wpj/view?usp=drive_link",
    ),
    (
        "image",
        "https://drive.google.com/file/d/19IioYHRpg2z0EgXbqhhZU5bcaE-1RWz6/view?usp=drive_link",
    ),
    (
        "document",
        "https://drive.google.com/file/d/1GHyNPHoznOsFfHGM5KrnIcHuEiRisT9z/view?usp=drive_link",
    ),
    (
        "document",
        "https://drive.google.com/file/d/1KUrJpLx7K_gZ-BicW1O7pvqOuQf8N3N0/view?usp=drive_link",
    ),
    ("link", "https://issuu.com/categories/business"),
    ("link", "https://www.hubspot.com/products/crm"),
]

CLIENT_NAMES = [
    "Ahlem",
    "Nissrine",
    "Mohammed",
    "Sara",
    "Youssef",
    "Khadija",
    "Omar",
    "Salma",
]

_MEDIA_CYCLE = itertools.cycle(DEMO_MEDIA)
_NAME_CYCLE = itertools.cycle(CLIENT_NAMES)


def _generate_next_payload() -> tuple[str, str]:
    """Retourne le prochain média ou lien et son type exact pour Sheets."""
    return next(_MEDIA_CYCLE)


def reset_demo_sheet() -> None:
    """Réinitialise le Google Sheet avec une première ligne prête à envoyer."""
    global _MEDIA_CYCLE

    worksheet = get_worksheet()
    worksheet.clear()
    worksheet.append_row(HEADERS, value_input_option="RAW")

    _MEDIA_CYCLE = itertools.cycle(DEMO_MEDIA)
    first_type, first_media = _generate_next_payload()
    first_row = [
        "Ahlem",
        DEMO_PHONE,
        first_type,
        first_media,
        "À_Envoyer",
        "",
    ]
    worksheet.append_row(first_row, value_input_option="RAW")
    print("Feuille réinitialisée avec la première ligne (Ahlem).", flush=True)


def _trim_old_sent_rows(worksheet: Any, clients: list[dict[str, Any]]) -> None:
    """Supprime la plus ancienne ligne déjà envoyée si le tableau dépasse MAX_DEMO_ROWS."""
    if len(clients) < MAX_DEMO_ROWS:
        return

    sent_rows = [
        c for c in clients if str(c.get("Statut") or "").strip() == "Déjà_Envoyé"
    ]
    if sent_rows:
        oldest_row = int(sent_rows[0]["row_index"])
        worksheet.delete_rows(oldest_row)
        print(f"Nettoyage : suppression de l'ancienne ligne {oldest_row}.", flush=True)


def _mutate_existing_row(worksheet: Any, sent_rows: list[dict[str, Any]]) -> int:
    """Repasse une ligne Déjà_Envoyé en À_Envoyer sans modifier son Nom_Client."""
    target = random.choice(sent_rows)
    row_index = int(target["row_index"])
    new_type, new_message = _generate_next_payload()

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

    print(
        f"Mise à jour ligne {row_index} ({target.get('Nom_Client', 'Client')}) -> "
        f"Statut='À_Envoyer' | Type='{new_type}'",
        flush=True,
    )
    return row_index


def _add_random_message(worksheet: Any, clients: list[dict[str, Any]]) -> int:
    """Ajoute une nouvelle ligne avec un vrai prénom dans Google Sheets."""
    _trim_old_sent_rows(worksheet, clients)

    msg_type, content = _generate_next_payload()
    client_name = next(_NAME_CYCLE)
    new_row = [client_name, DEMO_PHONE, msg_type, content, "À_Envoyer", ""]
    worksheet.append_row(new_row, value_input_option="RAW")

    print(
        f"Nouveau client ajouté : {client_name} | Type='{msg_type}' | Message={content}",
        flush=True,
    )
    return len(worksheet.get_all_values())


def simulate_crm_cycle(
    send_messages: bool = True,
) -> dict[str, Any] | int | None:
    """Effectue un cycle CRM et, au besoin, traite les messages en attente."""
    worksheet = get_worksheet()
    clients = get_all_clients()

    pending_rows = [
        client
        for client in clients
        if str(client.get("Statut") or "").strip() == "À_Envoyer"
    ]
    row_index = None
    if not pending_rows or not send_messages:
        sent_rows = [
            client
            for client in clients
            if str(client.get("Statut") or "").strip() == "Déjà_Envoyé"
        ]
        if sent_rows and random.choice(["update", "add"]) == "update":
            row_index = _mutate_existing_row(worksheet, sent_rows)
        else:
            row_index = _add_random_message(worksheet, clients)

    if not send_messages:
        return row_index

    stats = process_all_clients()
    print("Résultat envoi WhatsApp :", flush=True)
    print(json.dumps(stats, ensure_ascii=False, indent=2), flush=True)
    return stats


def run_continuous_simulation(interval: int) -> None:
    """Fait tourner le CRM et traite les envois toutes les `interval` secondes."""
    print(
        f"Démarrage de la simulation continue (intervalle : {interval}s). "
        "Appuyez sur Ctrl+C pour arrêter.",
        flush=True,
    )
    cycle = 0
    try:
        while True:
            cycle += 1
            print(
                f"\n--- Cycle de simulation #{cycle} ({datetime.now().strftime('%H:%M:%S')}) ---",
                flush=True,
            )
            simulate_crm_cycle()
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nSimulation arrêtée proprement par l'utilisateur (Ctrl+C).", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Simulateur CRM dynamique pour l'envoi WhatsApp multimédia."
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Réinitialise le Google Sheet avec une première ligne de démonstration.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=10,
        help="Délai en secondes entre deux cycles de modification et d'envoi (défaut : 10s).",
    )
    args = parser.parse_args()

    if args.reset:
        reset_demo_sheet()
        return

    run_continuous_simulation(max(5, args.interval))


if __name__ == "__main__":
    main()