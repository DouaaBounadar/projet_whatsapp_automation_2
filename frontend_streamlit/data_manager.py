"""Accès aux données Google Sheets pour le tableau de bord Streamlit."""

import sys
from datetime import datetime
from pathlib import Path
from typing import Sequence

import pandas as pd
from dotenv import load_dotenv

_PROJECT_DIR = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _PROJECT_DIR / "backend_cloud_function"
for _module_path in (_PROJECT_DIR, _BACKEND_DIR):
    if str(_module_path) not in sys.path:
        sys.path.insert(0, str(_module_path))

from backend_cloud_function.config import get_secret as _get_secret
from backend_cloud_function.rules_engine import MAX_MONTHLY_MESSAGES
from backend_cloud_function.sheets_api import get_all_clients

SHEET_COLUMNS = [
    "Nom_Client",
    "Telephone",
    "Type_Message",
    "Message",
    "Statut",
    "Date_Envoi",
    "Contexte",
]
_DATE_FORMAT = "%d/%m/%Y %H:%M"
_ENV_PATH = _PROJECT_DIR / "credentials" / ".env"


if _ENV_PATH.is_file():
    load_dotenv(_ENV_PATH, override=False)


def get_secret(key: str) -> str | None:
    """Expose la lecture commune des secrets au composant Streamlit."""
    return _get_secret(key)


def load_clients_df() -> pd.DataFrame:
    """Charge les messages avec un schéma stable, même si la feuille est vide."""
    clients = get_all_clients()
    df = pd.DataFrame.from_records(clients)
    if "row_index" not in df.columns:
        df["row_index"] = pd.Series(dtype="Int64")

    for column in SHEET_COLUMNS:
        if column not in df.columns:
            df[column] = pd.Series(dtype="object")

    non_empty_rows = (
        df[SHEET_COLUMNS]
        .fillna("")
        .astype(str)
        .apply(lambda column: column.str.strip().ne(""))
        .any(axis=1)
    )
    df = df.loc[non_empty_rows].copy()
    return df.reindex(columns=[*SHEET_COLUMNS, "row_index"])


def get_dashboard_metrics(df: pd.DataFrame) -> dict[str, int]:
    """Calcule l'état de la file et le quota de messages du mois courant."""
    status = df.get("Statut", pd.Series("", index=df.index)).astype("string")
    status = status.str.strip().fillna("")
    date_envoi = df.get("Date_Envoi", pd.Series(index=df.index, dtype="object"))
    sent_dates = pd.to_datetime(
        date_envoi,
        format=_DATE_FORMAT,
        errors="coerce",
    )
    now = datetime.now()

    pending = status.eq("À_Envoyer").fillna(False)
    sent = status.eq("Déjà_Envoyé").fillna(False)
    current_month = (
        sent_dates.dt.month.eq(now.month).fillna(False)
        & sent_dates.dt.year.eq(now.year).fillna(False)
    )

    return {
        "total_clients": len(df),
        "messages_a_envoyer": int(pending.sum()),
        "messages_deja_envoyes": int(sent.sum()),
        "quota_mensuel_utilise": int((sent & current_month).sum()),
        "quota_mensuel_max": MAX_MONTHLY_MESSAGES,
    }


def filter_by_statuses(
    df: pd.DataFrame, statuses: Sequence[str] | None
) -> pd.DataFrame:
    """Retourne une copie du DataFrame limitée aux statuts sélectionnés."""
    if not statuses:
        return df.copy()
    if "Statut" not in df.columns:
        return df.iloc[0:0].copy()
    return df.loc[df["Statut"].isin(statuses)].copy()


def filter_by_message_types(
    df: pd.DataFrame, message_types: Sequence[str] | None
) -> pd.DataFrame:
    """Retourne une copie du DataFrame limitée aux types de message sélectionnés."""
    if not message_types:
        return df.copy()
    if "Type_Message" not in df.columns:
        return df.iloc[0:0].copy()
    return df.loc[df["Type_Message"].isin(message_types)].copy()
