"""Tableau de bord des envois WhatsApp."""

import pandas as pd
import streamlit as st

from data_manager import (
    filter_by_message_types,
    filter_by_statuses,
    get_dashboard_metrics,
    load_clients_df,
)

st.set_page_config(
    page_title="Tableau de bord des envois",
    layout="wide",
)


@st.cache_data(ttl=300)
def _load_clients_df_cached() -> pd.DataFrame:
    return load_clients_df()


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
