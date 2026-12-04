"""Tableau de bord des envois WhatsApp."""

import re
import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st

_PROJECT_DIR = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _PROJECT_DIR / "backend_cloud_function"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from config import get_secret
from data_manager import (
    filter_by_message_types,
    filter_by_statuses,
    get_dashboard_metrics,
    load_clients_df,
)
from rules_engine import process_all_clients
from sheets_api import add_client
from simulate_crm import normalize_phone, reset_demo_sheet, simulate_crm_cycle

LIVE_SIMULATION_INTERVAL_SECONDS = 5
MAX_LIVE_SIMULATION_CYCLES = 30

st.set_page_config(
    page_title="Tableau de bord des envois",
    layout="wide",
)

DEMO_MEDIA_CATALOG = {
    "Vidéo Démo 1": {
        "type": "video",
        "url": "https://drive.google.com/file/d/10eD5831SBh4_h3taYuRWGSSwhxj-pbTS/view?usp=sharing",
    },
    "Vidéo Démo 2": {
        "type": "video",
        "url": "https://drive.google.com/file/d/1iXol3n1hU33elC1wayeH4RBWqO8n0XNz/view?usp=drive_link",
    },
    "Vidéo Démo 3": {
        "type": "video",
        "url": "https://drive.google.com/file/d/18Qp0KT8O7G3uM0StqbuHQSmqH8LZbYJi/view?usp=drive_link",
    },
    "Image Visuel 1": {
        "type": "image",
        "url": "https://drive.google.com/file/d/1BkHpW-GI0rPFrwkMbhG9F1xlfCgU0wpj/view?usp=drive_link",
    },
    "Image Visuel 2": {
        "type": "image",
        "url": "https://drive.google.com/file/d/19IioYHRpg2z0EgXbqhhZU5bcaE-1RWz6/view?usp=drive_link",
    },
    "PDF Brochure Commerciale": {
        "type": "document",
        "url": "https://drive.google.com/file/d/1GHyNPHoznOsFfHGM5KrnIcHuEiRisT9z/view?usp=drive_link",
    },
    "PDF Offre Tarifaire": {
        "type": "document",
        "url": "https://drive.google.com/file/d/1KUrJpLx7K_gZ-BicW1O7pvqOuQf8N3N0/view?usp=drive_link",
    },
    "Lien Catalogue Entreprise (Issuu)": {
        "type": "link",
        "url": "https://issuu.com/categories/business",
    },
    "Lien Catalogue Solutions CRM": {
        "type": "link",
        "url": "https://www.hubspot.com/products/crm",
    },
}


@st.cache_data(ttl=300)
def _load_clients_df_cached() -> pd.DataFrame:
    return load_clients_df()


def _is_valid_demo_phone(phone: str) -> bool:
    return phone.isdigit() and 8 <= len(phone) <= 15


def _get_demo_phone_defaults() -> tuple[str, str]:
    secret_phones = [
        normalize_phone(get_secret("DEMO_PHONE_1") or ""),
        normalize_phone(get_secret("DEMO_PHONE_2") or ""),
    ]
    defaults = [
        phone if _is_valid_demo_phone(phone) else ""
        for phone in secret_phones
    ]
    if all(defaults):
        return defaults[0], defaults[1]

    try:
        clients_df = _load_clients_df_cached()
    except Exception as exc:
        st.warning(
            "Impossible de récupérer les numéros de Google Sheets pour préremplir "
            f"les champs de démonstration : {exc}"
        )
        return defaults[0], defaults[1]

    if "Telephone" not in clients_df.columns:
        return defaults[0], defaults[1]

    sheet_phones = []
    for phone in clients_df["Telephone"].dropna().astype(str):
        normalized = normalize_phone(phone)
        if (
            _is_valid_demo_phone(normalized)
            and normalized not in sheet_phones
        ):
            sheet_phones.append(normalized)

    for index in range(2):
        if defaults[index]:
            continue
        candidate = next(
            (phone for phone in sheet_phones if phone not in defaults),
            "",
        )
        defaults[index] = candidate
    return defaults[0], defaults[1]


def _show_demo_result() -> None:
    result = st.session_state.pop("demo_result", None)
    if not result:
        return
    if "error" in result:
        st.error(result["error"])
        return

    st.success(result["message"])
    stats = result.get("stats")
    if stats is None:
        return
    if stats["erreurs"]:
        st.error("Détails des erreurs :\n" + "\n".join(stats["erreurs"]))
    elif stats["envoyes"] == 0:
        st.info("Aucun message n'a été envoyé.")


st.header("Espace Démonstration (1 Clic)")
default_demo_phone_1, default_demo_phone_2 = _get_demo_phone_defaults()
phone_1_column, phone_2_column = st.columns(2)
with phone_1_column:
    demo_phone_1 = st.text_input(
        "Numéro Démo 1 (principal)",
        value=default_demo_phone_1,
        key="demo_phone_1",
    )
with phone_2_column:
    demo_phone_2 = st.text_input(
        "Numéro Démo 2 (secondaire)",
        value=default_demo_phone_2,
        key="demo_phone_2",
    )
demo_phones = [demo_phone_1, demo_phone_2]

if st.button(
    "Envoyer maintenant les messages 'À_Envoyer'",
    type="primary",
    width="stretch",
):
    try:
        with st.spinner("Envoi des messages en cours..."):
            send_stats = process_all_clients()
        st.session_state["demo_result"] = {
            "message": f"{send_stats['envoyes']} message(s) envoyé(s).",
            "stats": send_stats,
        }
    except Exception as exc:
        st.session_state["demo_result"] = {"error": f"Échec de l'envoi : {exc}"}
    st.cache_data.clear()
    st.rerun()

st.caption("La réinitialisation efface le contenu actuel de la feuille.")
if st.button("Réinitialiser le dataset (--reset)", width="stretch"):
    try:
        with st.spinner("Réinitialisation du dataset..."):
            reset_demo_sheet(demo_phones=demo_phones)
        st.session_state["demo_result"] = {
            "message": "Dataset réinitialisé avec le premier média Google Drive."
        }
    except Exception as exc:
        st.session_state["demo_result"] = {
            "error": f"Impossible de réinitialiser le dataset : {exc}"
        }
    st.cache_data.clear()
    st.rerun()

start_column, stop_column = st.columns(2)
with start_column:
    if st.button(
        "Démarrer simulation live (5s)",
        width="stretch",
        disabled=st.session_state.get("sim_running", False),
    ):
        st.session_state["sim_running"] = True
        st.session_state["sim_cycles"] = 0
        st.session_state["sim_last_cycle_at"] = 0.0
        st.session_state["sim_status"] = "Simulation live démarrée."
        st.session_state["sim_status_is_error"] = False
        st.rerun()

with stop_column:
    if st.button(
        "Arrêter la simulation",
        width="stretch",
        disabled=not st.session_state.get("sim_running", False),
    ):
        st.session_state["sim_running"] = False
        st.session_state["sim_status"] = (
            f"Simulation arrêtée après {st.session_state.get('sim_cycles', 0)} cycle(s)."
        )
        st.session_state["sim_status_is_error"] = False
        st.rerun()

if st.session_state.get("sim_status"):
    if st.session_state.get("sim_status_is_error", False):
        st.error(st.session_state["sim_status"])
    else:
        st.info(st.session_state["sim_status"])

with st.expander("Nouveau test client immédiat", expanded=True):
    media_source = st.radio(
        "Source du média",
        ["Catalogue", "URL libre"],
        horizontal=True,
    )
    with st.form("new_demo_client"):
        demo_name = st.text_input("Nom du client")
        demo_phone = st.text_input("Numéro WhatsApp (ex. 2126...)")
        demo_context = st.text_area("Contexte / message à envoyer")
        if media_source == "Catalogue":
            demo_media_name = st.selectbox(
                "Média de démonstration",
                options=list(DEMO_MEDIA_CATALOG),
            )
        else:
            demo_media_type = st.selectbox(
                "Type de média",
                options=["link", "video", "image", "document"],
                format_func=lambda value: {
                    "link": "Lien web",
                    "video": "Vidéo",
                    "image": "Image",
                    "document": "Document PDF",
                }[value],
            )
            demo_media_url = st.text_input("URL du média")
        send_immediately = st.checkbox(
            "Envoyer immédiatement après l'ajout",
            value=False,
        )
        add_demo_client = st.form_submit_button("Ajouter le client")

    if add_demo_client:
        phone_digits = re.sub(r"\D", "", demo_phone)
        if not demo_name.strip():
            st.error("Saisissez le nom du client.")
        elif not 8 <= len(phone_digits) <= 15:
            st.error("Saisissez un numéro WhatsApp valide au format international.")
        elif not demo_context.strip():
            st.error("Saisissez le contexte ou le message à envoyer.")
        else:
            if media_source == "Catalogue":
                selected_media = DEMO_MEDIA_CATALOG[demo_media_name]
                message_type = selected_media["type"]
                message_url = selected_media["url"]
            else:
                message_type = demo_media_type
                message_url = demo_media_url.strip()
            if not message_url.lower().startswith(("http://", "https://")):
                st.error("Saisissez une URL valide commençant par http:// ou https://.")
            else:
                try:
                    with st.spinner("Ajout du client dans Google Sheets..."):
                        row_index = add_client(
                            demo_name,
                            phone_digits,
                            message_type,
                            message_url,
                            demo_context,
                        )
                        send_stats = (
                            process_all_clients(only_row_index=row_index)
                            if send_immediately
                            else None
                        )
                    result_message = (
                        f"{demo_name.strip()} ajouté(e) à la file d'envoi."
                    )
                    if send_stats is not None:
                        result_message = (
                            f"{demo_name.strip()} ajouté(e) ; "
                            f"{send_stats['envoyes']} message(s) envoyé(s)."
                        )
                    st.session_state["demo_result"] = {
                        "message": result_message,
                        "stats": send_stats,
                    }
                except Exception as exc:
                    st.session_state["demo_result"] = {
                        "error": f"Impossible d'ajouter ou d'envoyer le test : {exc}"
                    }
                st.cache_data.clear()
                st.rerun()

_show_demo_result()


def _highlight_status_rows(row: pd.Series) -> list[str]:
    statut = str(row.get("Statut", "")).strip()
    if statut == "À_Envoyer":
        style = "background-color: #fef08a; color: #111827; font-weight: 500;"
    elif statut == "Déjà_Envoyé":
        style = "background-color: #bbf7d0; color: #111827; font-weight: 500;"
    else:
        style = "background-color: #1f2937; color: #f9fafb;"
    return [style] * len(row)


title_column, refresh_column = st.columns([5, 1])
with title_column:
    st.title("Tableau de bord des envois WhatsApp")
    st.caption("Suivi des messages texte et multimédias depuis Google Sheets.")
with refresh_column:
    st.write("")
    if st.button("🔄 Actualiser les données", width="stretch"):
        st.cache_data.clear()
        st.rerun()

try:
    clients_df = _load_clients_df_cached()
except Exception as exc:
    st.error(f"Impossible de charger les messages depuis Google Sheets : {exc}")
    st.stop()

metrics = get_dashboard_metrics(clients_df)
kpi_columns = st.columns(3)
kpi_columns[0].metric("Messages à envoyer", metrics["messages_a_envoyer"])
kpi_columns[1].metric("Messages déjà envoyés", metrics["messages_deja_envoyes"])
kpi_columns[2].metric("Lignes vides ignorées", metrics["lignes_vides_ignorees"])

quota_used = metrics["quota_mensuel_utilise"]
quota_limit = metrics["quota_mensuel_max"]
quota_label = f"{quota_used:,}".replace(",", " ")
st.progress(
    min(quota_used / quota_limit, 1.0),
    text=f"{quota_label} / 1 000 messages envoyés ce mois-ci",
)

if metrics["lignes_vides_ignorees"]:
    st.warning(
        f"{metrics['lignes_vides_ignorees']} ligne(s) « À_Envoyer » sans message "
        "seront ignorées."
    )

st.divider()
st.header("Dataset des messages")

filter_column, type_column, search_column = st.columns([2, 2, 3])
with filter_column:
    available_statuses = sorted(
        clients_df["Statut"].dropna().astype(str).unique().tolist()
    )
    selected_statuses = st.multiselect(
        "Filtrer par statut",
        options=available_statuses,
        default=available_statuses,
    )
with type_column:
    available_types = sorted(
        clients_df["Type_Message"].dropna().astype(str).unique().tolist()
    )
    selected_types = st.multiselect(
        "Filtrer par type de message",
        options=available_types,
        default=available_types,
    )
with search_column:
    search_text = st.text_input("Rechercher par client ou contenu")

filtered_clients = filter_by_statuses(clients_df, selected_statuses)
filtered_clients = filter_by_message_types(filtered_clients, selected_types)
if search_text.strip():
    search_mask = pd.Series(False, index=filtered_clients.index)
    for column in ("Nom_Client", "Message"):
        if column in filtered_clients.columns:
            search_mask |= filtered_clients[column].astype("string").str.contains(
                search_text.strip(),
                case=False,
                na=False,
                regex=False,
            )
    filtered_clients = filtered_clients.loc[search_mask]

st.caption(f"{len(filtered_clients)} message(s) affiché(s).")
st.dataframe(
    filtered_clients.style.apply(_highlight_status_rows, axis=1),
    width="stretch",
    hide_index=True,
)

if st.session_state.get("sim_running", False):
    sim_cycles = int(st.session_state.get("sim_cycles", 0))
    if sim_cycles >= MAX_LIVE_SIMULATION_CYCLES:
        st.session_state["sim_running"] = False
        st.session_state["sim_status"] = (
            f"Limite de {MAX_LIVE_SIMULATION_CYCLES} cycles atteinte."
        )
        st.session_state["sim_status_is_error"] = False
        st.cache_data.clear()
        st.rerun()

    last_cycle_at = float(st.session_state.get("sim_last_cycle_at", 0.0))
    wait_seconds = LIVE_SIMULATION_INTERVAL_SECONDS - (
        time.monotonic() - last_cycle_at
    )
    if last_cycle_at and wait_seconds > 0:
        time.sleep(wait_seconds)

    try:
        row_index = simulate_crm_cycle(
            send_messages=False,
            demo_phones=demo_phones,
        )
        if not isinstance(row_index, int):
            raise RuntimeError("La simulation CRM n'a pas retourné de ligne à envoyer.")
        send_stats = process_all_clients(only_row_index=row_index)
    except Exception as exc:
        st.session_state["sim_running"] = False
        st.session_state["sim_status"] = (
            f"Simulation arrêtée après {sim_cycles} cycle(s) : {exc}"
        )
        st.session_state["sim_status_is_error"] = True
        st.cache_data.clear()
        st.rerun()
    else:
        cycle_number = sim_cycles + 1
        st.session_state["sim_cycles"] = cycle_number
        st.session_state["sim_last_cycle_at"] = time.monotonic()
        sent_count = send_stats["envoyes"]
        if send_stats["erreurs"]:
            st.session_state["sim_status"] = (
                f"Cycle {cycle_number}/{MAX_LIVE_SIMULATION_CYCLES} : "
                f"{sent_count} message(s) envoyé(s).\n"
                + "\n".join(send_stats["erreurs"])
            )
            st.session_state["sim_status_is_error"] = True
        else:
            st.session_state["sim_status"] = (
                f"Cycle {cycle_number}/{MAX_LIVE_SIMULATION_CYCLES} : "
                f"{sent_count} message(s) envoyé(s)."
            )
            st.session_state["sim_status_is_error"] = False

        st.cache_data.clear()
        if cycle_number >= MAX_LIVE_SIMULATION_CYCLES:
            st.session_state["sim_running"] = False
            st.session_state["sim_status"] += (
                f"\nLimite de {MAX_LIVE_SIMULATION_CYCLES} cycles atteinte."
            )
        else:
            time.sleep(LIVE_SIMULATION_INTERVAL_SECONDS)
        st.rerun()
