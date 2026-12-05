"""Tableau de bord des envois WhatsApp."""

import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st

_PROJECT_DIR = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _PROJECT_DIR / "backend_cloud_function"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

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


header_column, refresh_column = st.columns([4, 1])
with header_column:
    st.title("Tableau de bord des envois WhatsApp")
    st.caption("Suivi des campagnes WhatsApp depuis Google Sheets.")
with refresh_column:
    st.write("")
    if st.button("🔄 Actualiser", width="stretch"):
        st.cache_data.clear()
        st.rerun()

try:
    clients_df = _load_clients_df_cached()
except Exception as exc:
    st.error(f"Impossible de charger les messages depuis Google Sheets : {exc}")
    st.stop()

if "Contexte" in clients_df.columns:
    clients_df["Contexte"] = clients_df["Contexte"].fillna("")

metrics = get_dashboard_metrics(clients_df)
kpi_columns = st.columns(3, gap="large")
kpi_labels = (
    ("Messages à envoyer", metrics["messages_a_envoyer"]),
    ("Messages déjà envoyés", metrics["messages_deja_envoyes"]),
    ("Total clients", metrics["total_clients"]),
)
for column, (label, value) in zip(kpi_columns, kpi_labels):
    with column:
        with st.container(border=True):
            st.metric(label, value)

quota_used = metrics["quota_mensuel_utilise"]
quota_limit = metrics["quota_mensuel_max"]
quota_label = f"{quota_used:,}".replace(",", " ")
st.progress(
    min(quota_used / quota_limit, 1.0),
    text=f"{quota_label} / {quota_limit:,} messages envoyés ce mois-ci".replace(
        ",", " "
    ),
)

st.header("Pilotage & Simulation des Campagnes")
simulation_column, client_column = st.columns(2, gap="large")
with simulation_column:
    with st.container(border=True):
        st.subheader("Contrôle de la simulation")
        st.caption("La réinitialisation remplace les données actuelles de la feuille.")
        if st.button("🔄 Réinitialiser le dataset", width="stretch"):
            try:
                with st.spinner("Réinitialisation du dataset..."):
                    reset_demo_sheet()
                st.session_state["sim_running"] = False
                st.session_state["sim_cycles"] = 0
                st.session_state["sim_status"] = (
                    "Dataset réinitialisé avec cinq clients de démonstration."
                )
                st.session_state["sim_status_is_error"] = False
            except Exception as exc:
                st.session_state["sim_status"] = (
                    f"Impossible de réinitialiser le dataset : {exc}"
                )
                st.session_state["sim_status_is_error"] = True
            st.cache_data.clear()
            st.rerun()

        start_column, stop_column = st.columns(2)
        with start_column:
            if st.button(
                "▶️ Démarrer simulation (5s)",
                width="stretch",
                disabled=st.session_state.get("sim_running", False),
            ):
                st.session_state["sim_running"] = True
                st.session_state["sim_cycles"] = 0
                st.session_state["sim_last_cycle_at"] = 0.0
                st.session_state["sim_status"] = "Simulation démarrée."
                st.session_state["sim_status_is_error"] = False
                st.rerun()
        with stop_column:
            if st.button(
                "⏹️ Arrêter",
                width="stretch",
                disabled=not st.session_state.get("sim_running", False),
            ):
                st.session_state["sim_running"] = False
                st.session_state["sim_status"] = (
                    "Simulation arrêtée après "
                    f"{st.session_state.get('sim_cycles', 0)} cycle(s)."
                )
                st.session_state["sim_status_is_error"] = False
                st.rerun()

        sim_status = st.session_state.get("sim_status")
        if sim_status:
            if st.session_state.get("sim_status_is_error", False):
                st.error(sim_status)
            else:
                st.info(sim_status)
        elif st.session_state.get("sim_running", False):
            st.info("Simulation en cours.")
        else:
            st.caption("Simulation arrêtée.")

with client_column:
    with st.container(border=True):
        st.subheader("Nouveau test client immédiat")
        media_source = st.radio(
            "Source du média",
            ["Catalogue", "URL libre"],
            horizontal=True,
        )
        with st.form("new_demo_client"):
            demo_name = st.text_input("Nom du client")
            demo_phone = st.text_input(
                "Numéro WhatsApp",
                value="212709209864",
            )
            demo_context = st.text_area("Message à envoyer avec le média")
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
            phone_digits = normalize_phone(demo_phone)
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
                    st.error(
                        "Saisissez une URL valide commençant par http:// ou https://."
                    )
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
                            "error": (
                                "Impossible d'ajouter ou d'envoyer le test : "
                                f"{exc}"
                            )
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


st.divider()
st.header("Suivi des Messages Clients")

filter_column, type_column, search_column = st.columns([2, 2, 3])
with filter_column:
    available_statuses = sorted(
        clients_df["Statut"].dropna().astype(str).unique().tolist()
    )
    selected_statuses = st.multiselect(
        "Filtrer par statut",
        options=available_statuses,
        default=available_statuses,
        placeholder="Tous",
    )
with type_column:
    available_types = sorted(
        clients_df["Type_Message"].dropna().astype(str).unique().tolist()
    )
    selected_types = st.multiselect(
        "Filtrer par type de message",
        options=available_types,
        default=available_types,
        placeholder="Tous",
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
        row_index = simulate_crm_cycle(send_messages=False)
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
