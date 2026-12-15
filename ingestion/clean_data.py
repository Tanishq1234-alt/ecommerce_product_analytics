"""Reproducible cleaning pipeline: raw GA4 rows -> analytical tables.

Every step is deterministic and every removal is counted in ``CleanResult.quality``
so nothing is dropped silently. Assumptions are documented in
``docs/analytical_methodology.md``.

Key modelling decisions
-----------------------
* A *session* is the pair (user_pseudo_id, ga_session_id).
* The analysis day is the **UTC calendar day** of ``event_timestamp``.
* One raw row is one event x item, so event-level fields repeat on every item row.
  Events are therefore de-duplicated on (user, session, timestamp, name, transaction).
* An *order* is a unique ``transaction_id``. Purchase events can be re-fired by the
  tracking code, so duplicates are removed by transaction_id (earliest event wins).
* Purchase events without a usable transaction_id cannot be de-duplicated and are
  quarantined (excluded everywhere, and reported).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

import config

# --------------------------------------------------------------------------- #
# Channel grouping
# --------------------------------------------------------------------------- #
SOCIAL_SOURCES = (
    "facebook", "instagram", "twitter", "t.co", "linkedin", "pinterest",
    "tiktok", "reddit", "youtube", "snapchat",
)
SEARCH_ENGINES = ("google", "bing", "yahoo", "duckduckgo", "baidu", "ecosia")


def map_channel(source: str | None, medium: str | None) -> str:
    """Map a (source, medium) pair to a default-channel-grouping style label."""
    s = "" if source is None or pd.isna(source) else str(source).strip().lower()
    m = "" if medium is None or pd.isna(medium) else str(medium).strip().lower()
    is_social = any(k in s for k in SOCIAL_SOURCES)

    if not s and not m:
        return "Unassigned"
    if m in {"cpc", "ppc", "paidsearch", "paid search"}:
        return "Paid Social" if is_social else "Paid Search"
    if m in {"paid_social", "paid-social", "paidsocial"}:
        return "Paid Social"
    if m in {"display", "cpm", "banner"}:
        return "Display"
    if m in {"affiliate", "affiliates"}:
        return "Affiliates"
    if m == "email" or s in {"email", "newsletter"}:
        return "Email"
    if m == "organic":
        return "Organic Search"
    if m in {"social", "social-network", "social network", "sm"} or (is_social and m in {"referral", ""}):
        return "Organic Social"
    if m == "referral":
        return "Referral"
    if m == "(none)" or s == "(direct)":
        return "Direct"
    return "Other"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _null_tokens(series: pd.Series) -> pd.Series:
    """Trim text and convert GA4 'no value' tokens to missing."""
    s = series.astype("string").str.strip()
    mask = s.isna() | s.str.lower().isin(config.NULL_TOKENS)
    return s.mask(mask)


def _num(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


@dataclass
class CleanResult:
    events: pd.DataFrame
    event_items: pd.DataFrame
    sessions: pd.DataFrame
    users: pd.DataFrame
    orders: pd.DataFrame
    order_items: pd.DataFrame
    quality: dict = field(default_factory=dict)


EMPTY_EVENTS_COLS = ["event_id", "event_ts", "event_date", "event_name", "user_id", "session_id", "transaction_id"]


def clean_events(raw: pd.DataFrame) -> CleanResult:
    """Run the full cleaning pipeline on a raw (all-text) DataFrame."""
    q: dict = {"rows_raw": int(len(raw))}
    df = raw.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    for col in config.RAW_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA

    # 1. Normalise text columns / null tokens -------------------------------- #
    text_cols = [
        "event_name", "user_pseudo_id", "ga_session_id", "device_category", "country",
        "source", "medium", "transaction_id", "item_id", "item_name", "item_category",
    ]
    for col in text_cols:
        df[col] = _null_tokens(df[col])

    # 2. Timestamps ------------------------------------------------------------ #
    ts = pd.to_datetime(_num(df["event_timestamp"]), unit="us", errors="coerce", utc=True)
    fallback = pd.to_datetime(df["event_date"], format="%Y%m%d", errors="coerce", utc=True)
    imputed = ts.isna() & fallback.notna()
    q["timestamps_imputed_from_event_date"] = int(imputed.sum())
    ts = ts.fillna(fallback)
    bad_ts = ts.isna()
    q["rows_dropped_unparseable_timestamp"] = int(bad_ts.sum())
    df["ts"] = ts.dt.tz_localize(None)
    df["ts_imputed"] = imputed.reindex(df.index).fillna(False).astype(bool)   # low-confidence (midnight) timestamps
    df = df[~bad_ts]

    # 3. Required identifiers ---------------------------------------------------- #
    session_num = _num(df["ga_session_id"])
    df["ga_session_id"] = session_num.astype("Int64").astype("string")
    required_null = df[["user_pseudo_id", "event_name", "ga_session_id"]].isna().any(axis=1)
    q["rows_dropped_missing_identifier"] = int(required_null.sum())
    df = df[~required_null]
    df["event_name"] = df["event_name"].str.lower()

    # 4. Exact duplicate rows --------------------------------------------------- #
    before = len(df)
    df = df.drop_duplicates(subset=config.RAW_COLUMNS)
    q["rows_dropped_exact_duplicates"] = int(before - len(df))

    # 5. Numeric coercion & validity -------------------------------------------- #
    df["price"] = _num(df["price"])
    df["quantity"] = _num(df["quantity"])
    df["purchase_revenue"] = _num(df["purchase_revenue"])
    q["invalid_negative_values_nulled"] = int(
        (df["price"] < 0).sum() + (df["quantity"] < 0).sum() + (df["purchase_revenue"] < 0).sum()
    )
    for col in ("price", "quantity", "purchase_revenue"):
        df.loc[df[col] < 0, col] = np.nan
    has_item = df["item_id"].notna()
    df.loc[has_item & df["quantity"].isna(), "quantity"] = 1.0  # documented default
    df["item_revenue"] = df["price"] * df["quantity"]
    df["item_category"] = df["item_category"].fillna("Uncategorized")

    # 6. Purchases: quarantine missing transaction ids, de-duplicate the rest ------- #
    is_purchase = df["event_name"] == "purchase"
    no_tid = is_purchase & df["transaction_id"].isna()
    q["purchase_events_quarantined_no_transaction_id"] = int(
        df.loc[no_tid, ["user_pseudo_id", "ga_session_id", "ts"]].drop_duplicates().shape[0]
    )
    q["revenue_quarantined_no_transaction_id"] = float(
        df.loc[no_tid].drop_duplicates(["user_pseudo_id", "ga_session_id", "ts"])["purchase_revenue"].sum()
    )
    df = df[~no_tid]

    is_purchase = df["event_name"] == "purchase"
    purchases = df[is_purchase]
    n_purchase_events_before = purchases.drop_duplicates(
        ["user_pseudo_id", "ga_session_id", "ts", "transaction_id"]).shape[0]
    # A transaction is one order no matter how many times the tag fired. Keep ONE row per
    # (transaction_id, item_id), preferring rows with a real (non-imputed) timestamp and then the
    # earliest fire. De-duplicating per item (not per timestamp) means a single row with an imputed
    # timestamp can never cause the genuine item rows of its order to be discarded.
    ordered = purchases.sort_values(["ts_imputed", "ts"], kind="mergesort")
    dup_item_row = pd.Series(
        list(zip(ordered["transaction_id"], ordered["item_id"].fillna(""))), index=ordered.index).duplicated()
    df = df.drop(index=ordered.index[dup_item_row.to_numpy()])
    # Give every surviving row of an order the same timestamp: the earliest real one if available.
    p_mask = df["event_name"] == "purchase"
    real = df.loc[p_mask & ~df["ts_imputed"]].groupby("transaction_id")["ts"].min()
    anyts = df.loc[p_mask].groupby("transaction_id")["ts"].min()
    order_ts = real.reindex(anyts.index).fillna(anyts)
    if p_mask.any():
        df.loc[p_mask, "ts"] = pd.to_datetime(df.loc[p_mask, "transaction_id"].map(order_ts))
    n_purchase_events_after = int(df.loc[p_mask, "transaction_id"].nunique())
    q["duplicate_purchase_events_removed"] = int(n_purchase_events_before - n_purchase_events_after)

    # 7. Event identity ---------------------------------------------------------- #
    df["session_id"] = df["user_pseudo_id"] + "." + df["ga_session_id"]
    df = df.sort_values(["ts", "user_pseudo_id", "session_id", "event_name"], kind="mergesort")
    key = ["user_pseudo_id", "session_id", "ts", "event_name", "transaction_id"]
    df["event_id"] = df.groupby(key, sort=False, dropna=False).ngroup() + 1
    df["event_date"] = df["ts"].dt.strftime("%Y-%m-%d")

    if df.empty:
        return _empty_result(q)

    events = (
        df.drop_duplicates("event_id")[
            ["event_id", "ts", "event_date", "event_name", "user_pseudo_id", "session_id", "transaction_id"]
        ]
        .rename(columns={"ts": "event_ts", "user_pseudo_id": "user_id"})
        .reset_index(drop=True)
    )
    events["event_ts"] = events["event_ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
    q["events_clean"] = int(len(events))

    items_all = df[df["item_id"].notna()]
    # Item-level rows of item events (view_item / add_to_cart / begin_checkout / purchase) that
    # lack an item_id cannot be attributed to a product and are excluded from item tables.
    item_events = df["event_name"].isin(["view_item", "add_to_cart", "begin_checkout", "purchase"])
    q["item_event_rows_missing_item_id"] = int((item_events & df["item_id"].isna()).sum())
    event_items = (
        items_all.drop_duplicates(["event_id", "item_id"])[
            ["event_id", "event_name", "event_date", "user_pseudo_id", "session_id",
             "item_id", "item_name", "item_category", "price", "quantity", "item_revenue"]
        ]
        .rename(columns={"user_pseudo_id": "user_id"})
        .reset_index(drop=True)
    )

    # 8. Sessions ------------------------------------------------------------------ #
    first_vals = df.groupby("session_id")[["device_category", "country", "source", "medium"]].first()
    sess = events.groupby("session_id").agg(
        user_id=("user_id", "first"),
        session_start_ts=("event_ts", "min"),
        n_events=("event_id", "count"),
    )
    sess = sess.join(first_vals)
    sess["device_category"] = sess["device_category"].fillna("unknown").str.lower()
    sess["country"] = sess["country"].fillna("unknown")
    sess["source"] = sess["source"].fillna("unknown")
    sess["medium"] = sess["medium"].fillna("unknown")
    pair_channel = {
        pair: map_channel(*(None if v == "unknown" else v for v in pair))
        for pair in set(zip(sess["source"], sess["medium"]))
    }
    sess["channel"] = [pair_channel[p] for p in zip(sess["source"], sess["medium"])]
    sess["session_date"] = sess["session_start_ts"].str[:10]

    flags = (
        events.assign(v=1)
        .pivot_table(index="session_id", columns="event_name", values="v", aggfunc="max", fill_value=0)
        .reindex(columns=[s for s, _ in config.FUNNEL_STAGES], fill_value=0)
    )
    for stage, _ in config.FUNNEL_STAGES:
        sess[f"has_{stage}"] = flags[stage].reindex(sess.index).fillna(0).astype(int)
    # Stage 1 is "every session", whether or not a session_start event was captured.
    sess["has_session_start"] = 1

    sess = sess.reset_index().sort_values(["user_id", "session_start_ts", "session_id"])
    sess["session_number"] = sess.groupby("user_id").cumcount() + 1
    sess["is_first_session"] = (sess["session_number"] == 1).astype(int)
    sessions = sess[
        ["session_id", "user_id", "session_start_ts", "session_date", "device_category", "country",
         "source", "medium", "channel", "n_events", "session_number", "is_first_session",
         "has_session_start", "has_view_item", "has_add_to_cart", "has_begin_checkout", "has_purchase"]
    ].reset_index(drop=True)

    # 9. Users (first-touch attribution) ------------------------------------------ #
    first_sess = sessions[sessions["is_first_session"] == 1].set_index("user_id")
    users = pd.DataFrame({
        "first_seen_date": sessions.groupby("user_id")["session_date"].min(),
        "last_seen_date": sessions.groupby("user_id")["session_date"].max(),
        "n_sessions": sessions.groupby("user_id")["session_id"].count(),
        "acquisition_channel": first_sess["channel"],
        "first_device": first_sess["device_category"],
        "first_country": first_sess["country"],
    }).reset_index().rename(columns={"index": "user_id"})
    users = users[["user_id", "first_seen_date", "last_seen_date", "acquisition_channel",
                   "first_device", "first_country", "n_sessions"]]

    # 10. Orders (unique transaction_id) -------------------------------------------- #
    p = df[df["event_name"] == "purchase"]
    if p.empty:
        orders = pd.DataFrame(columns=["transaction_id", "user_id", "session_id", "order_ts", "order_date",
                                       "revenue", "n_items", "order_number", "is_repeat_order"])
        order_items = pd.DataFrame(columns=["transaction_id", "item_id", "item_name", "item_category",
                                            "price", "quantity", "item_revenue"])
    else:
        g = p.groupby("transaction_id")
        orders = pd.DataFrame({
            "user_id": g["user_pseudo_id"].first(),
            "session_id": g["session_id"].first(),
            "order_ts": g["ts"].min(),
            "event_revenue": g["purchase_revenue"].first(),
            "items_revenue": g["item_revenue"].sum(min_count=1),
            "n_items": g["item_id"].nunique(),
        }).reset_index()
        both = orders["event_revenue"].notna() & orders["items_revenue"].notna()
        denom = orders.loc[both, "items_revenue"].replace(0, np.nan)
        mismatch = ((orders.loc[both, "event_revenue"] - orders.loc[both, "items_revenue"]).abs() / denom) > 0.01
        q["orders_revenue_vs_items_mismatch_over_1pct"] = int(mismatch.sum())
        orders["revenue"] = orders["event_revenue"].fillna(orders["items_revenue"])
        q["orders_missing_revenue_set_to_zero"] = int(orders["revenue"].isna().sum())
        orders["revenue"] = orders["revenue"].fillna(0.0)
        orders = orders.sort_values(["user_id", "order_ts", "transaction_id"])
        orders["order_number"] = orders.groupby("user_id").cumcount() + 1
        orders["is_repeat_order"] = (orders["order_number"] > 1).astype(int)
        orders["order_date"] = orders["order_ts"].dt.strftime("%Y-%m-%d")
        orders["order_ts"] = orders["order_ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
        orders = orders[["transaction_id", "user_id", "session_id", "order_ts", "order_date",
                         "revenue", "n_items", "order_number", "is_repeat_order"]].reset_index(drop=True)

        oi = event_items[event_items["event_name"] == "purchase"].merge(
            events[["event_id", "transaction_id"]], on="event_id", how="left")
        order_items = oi[["transaction_id", "item_id", "item_name", "item_category", "price",
                          "quantity", "item_revenue"]].dropna(subset=["item_revenue"]).reset_index(drop=True)
        q["order_items_revenue_total"] = float(order_items["item_revenue"].sum())

    q.update({
        "sessions": int(len(sessions)),
        "users": int(len(users)),
        "orders": int(len(orders)),
        "orders_revenue_total": float(orders["revenue"].sum()),
        "date_min": str(events["event_date"].min()),
        "date_max": str(events["event_date"].max()),
        "unknown_device_sessions": int((sessions["device_category"] == "unknown").sum()),
        "unassigned_channel_sessions": int((sessions["channel"] == "Unassigned").sum()),
    })
    return CleanResult(events, event_items, sessions, users, orders, order_items, q)


def _empty_result(q: dict) -> CleanResult:
    """Return well-formed empty tables (used when nothing survives cleaning)."""
    e = pd.DataFrame(columns=EMPTY_EVENTS_COLS)
    s = pd.DataFrame(columns=[
        "session_id", "user_id", "session_start_ts", "session_date", "device_category", "country",
        "source", "medium", "channel", "n_events", "session_number", "is_first_session",
        "has_session_start", "has_view_item", "has_add_to_cart", "has_begin_checkout", "has_purchase"])
    u = pd.DataFrame(columns=["user_id", "first_seen_date", "last_seen_date", "acquisition_channel",
                              "first_device", "first_country", "n_sessions"])
    o = pd.DataFrame(columns=["transaction_id", "user_id", "session_id", "order_ts", "order_date",
                              "revenue", "n_items", "order_number", "is_repeat_order"])
    oi = pd.DataFrame(columns=["transaction_id", "item_id", "item_name", "item_category", "price",
                               "quantity", "item_revenue"])
    ei = pd.DataFrame(columns=["event_id", "event_name", "event_date", "user_id", "session_id", "item_id",
                               "item_name", "item_category", "price", "quantity", "item_revenue"])
    q.update({"events_clean": 0, "sessions": 0, "users": 0, "orders": 0})
    return CleanResult(e, ei, s, u, o, oi, q)
