"""Configuration locale et secrets Streamlit Cloud."""

import os
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_DIR = Path(__file__).resolve().parents[1]
_ENV_PATH = _PROJECT_DIR / "credentials" / ".env"


def get_secret(key: str) -> str | None:
    """Lit d'abord l'environnement local, puis les secrets Streamlit."""
    if _ENV_PATH.is_file():
        load_dotenv(_ENV_PATH, override=False)

    value = os.getenv(key)
    if value and value.strip():
        return value

    try:
        import streamlit as st
    except ImportError:
        return None

    try:
        secret = st.secrets.get(key)
    except (FileNotFoundError, KeyError):
        return None
    if secret is None:
        return None
    return str(secret)
