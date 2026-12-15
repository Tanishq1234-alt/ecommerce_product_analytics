"""Data access for the dashboard: cached table loading and filter -> context building."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import streamlit as st

import config
from analytics.common import apply_filters, to_date
from analytics.retention_analysis import build_activity
from database.connection import get_connection, read_table


class DatabaseMissing(RuntimeError):
    pass


@st.cache_data(show_spinner="Loading analytics tables...")
def load_tables(db_path: str, mtime: float) -> dict:
    """Read every table once (cache is keyed on the DB file's modification time)."""
    conn = get_connection(db_path)
    try:
        t = {name: read_table(conn, name) for name in
             ("sessions", "users", "orders", "order_items", "event_items", "data_source")}
    finally:
        conn.close()
    t["sessions"]["session_date"] = to_date(t["sessions"]["session_date"])
    t["sessions"]["session_start_ts"] = pd.to_datetime(t["sessions"]["session_start_ts"])
    for c in ("first_seen_date", "last_seen_date"):
        t["users"][c] = to_date(t["users"][c])
    t["orders"]["order_date"] = to_date(t["orders"]["order_date"])
    t["orders"]["order_ts"] = pd.to_datetime(t["orders"]["order_ts"])
    t["event_items"]["event_date"] = to_date(t["event_items"]["event_date"])
    src = {r.key: r.value for r in t["data_source"].itertuples()}
    t["source"] = {
        "is_synthetic": str(src.get("is_synthetic", "false")).lower() == "true",
        "description": str(src.get("description", "")),
        "files": json.loads(src["files"]) if "files" in src else [],
    }
    t["quality"] = json.loads(src["quality_summary"]) if "quality_summary" in src else {}
    return t


def get_tables() -> dict:
    db = Path(config.DB_PATH)
    if not db.exists():
        raise DatabaseMissing(
            "The analytics database has not been built yet. Run:  python -m ingestion.pipeline")
    return load_tables(str(db), db.stat().st_mtime)


@dataclass
class Context:
    """Everything a page needs, already filtered."""
    sessions: pd.DataFrame            # filtered by date + device + country + channel
    orders: pd.DataFrame              # orders placed in the filtered sessions
    order_items: pd.DataFrame
    item_events: pd.DataFrame
    users_all: pd.DataFrame
    users_cohort: pd.DataFrame        # users ACQUIRED in range, matching acquisition device/country/channel
    activity_cohort: pd.DataFrame     # all activity of users_cohort (not cut by the date filter)
    orders_cohort: pd.DataFrame       # all orders of users_cohort
    as_of: pd.Timestamp               # last day of data
    data_min: pd.Timestamp
    filters: dict = field(default_factory=dict)
    source: dict = field(default_factory=dict)
    quality: dict = field(default_factory=dict)


def build_context(tables: dict, start, end, devices, countries, channels) -> Context:
    s_all, o_all = tables["sessions"], tables["orders"]
    sessions = apply_filters(s_all, start, end, devices, countries, channels)
    ids = set(sessions["session_id"])
    orders = o_all[o_all["session_id"].isin(ids)]
    order_items = tables["order_items"][tables["order_items"]["transaction_id"].isin(set(orders["transaction_id"]))]
    item_events = tables["event_items"][tables["event_items"]["session_id"].isin(ids)]

    users = tables["users"]
    u = users[(users["first_seen_date"] >= pd.Timestamp(start)) & (users["first_seen_date"] <= pd.Timestamp(end))]
    u = u[u["first_device"].isin(devices) & u["first_country"].isin(countries) & u["acquisition_channel"].isin(channels)]
    cohort_ids = set(u["user_id"])
    activity = build_activity(s_all[s_all["user_id"].isin(cohort_ids)])
    orders_cohort = o_all[o_all["user_id"].isin(cohort_ids)]

    return Context(
        sessions=sessions, orders=orders, order_items=order_items, item_events=item_events,
        users_all=users, users_cohort=u, activity_cohort=activity, orders_cohort=orders_cohort,
        as_of=s_all["session_date"].max(), data_min=s_all["session_date"].min(),
        filters={"start": start, "end": end, "devices": devices, "countries": countries, "channels": channels},
        source=tables["source"], quality=tables["quality"],
    )
