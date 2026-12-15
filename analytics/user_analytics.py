"""Module 1 - User behaviour analytics.

An *active user* on a day is a user with at least one session starting that (UTC) day.
All functions take the ``sessions`` table (optionally pre-filtered) and return tidy
DataFrames / dicts; nothing here touches the database or Streamlit.
"""
from __future__ import annotations

import pandas as pd

from analytics.common import period_start, safe_div, to_date


def active_users_by_period(sessions: pd.DataFrame, freq: str = "D") -> pd.DataFrame:
    """Distinct active users per day ('D' -> DAU), ISO week ('W' -> WAU) or month ('M' -> MAU)."""
    if sessions.empty:
        return pd.DataFrame(columns=["period", "active_users"])
    p = period_start(sessions["session_date"], freq)
    out = sessions.assign(period=p).groupby("period")["user_id"].nunique().rename("active_users")
    return out.reset_index()


def dau_mau_ratio(sessions: pd.DataFrame, window_days: int = 30) -> dict:
    """Stickiness = average DAU over the last ``window_days`` / distinct users in that window.

    If the data spans fewer than ``window_days`` the available span is used and reported.
    Days with no activity count as DAU = 0.
    """
    if sessions.empty:
        return {"avg_dau": float("nan"), "mau": 0, "ratio": float("nan"), "window_days": 0}
    d = to_date(sessions["session_date"])
    as_of = d.max()
    start = max(d.min(), as_of - pd.Timedelta(days=window_days - 1))
    in_win = sessions[(d >= start) & (d <= as_of)]
    span = (as_of - start).days + 1
    daily = in_win.assign(d=to_date(in_win["session_date"])).groupby("d")["user_id"].nunique()
    avg_dau = float(daily.sum() / span)
    mau = int(in_win["user_id"].nunique())
    return {"avg_dau": avg_dau, "mau": mau, "ratio": safe_div(avg_dau, mau), "window_days": span}


def new_vs_returning(sessions: pd.DataFrame, users: pd.DataFrame) -> pd.DataFrame:
    """Daily active users split into new (first-ever active day = this day) and returning.

    ``users.first_seen_date`` is the *global* first day, so a date filter on ``sessions``
    does not make existing users look new.
    """
    if sessions.empty:
        return pd.DataFrame(columns=["date", "new_users", "returning_users", "total"])
    act = sessions.assign(date=to_date(sessions["session_date"]))[["user_id", "date"]].drop_duplicates()
    first = users[["user_id", "first_seen_date"]].assign(first_seen_date=lambda x: to_date(x["first_seen_date"]))
    act = act.merge(first, on="user_id", how="left")
    act["is_new"] = act["date"] == act["first_seen_date"]
    out = act.groupby("date")["is_new"].agg(new_users="sum", total="count").reset_index()
    out["returning_users"] = out["total"] - out["new_users"]
    out["new_users"] = out["new_users"].astype(int)
    return out[["date", "new_users", "returning_users", "total"]]


def engagement_summary(sessions: pd.DataFrame) -> dict:
    """Headline engagement metrics for the sessions in scope."""
    n_sessions = len(sessions)
    n_users = sessions["user_id"].nunique() if n_sessions else 0
    return {
        "users": int(n_users),
        "sessions": int(n_sessions),
        "sessions_per_user": safe_div(n_sessions, n_users),
        "events_per_session": float(sessions["n_events"].mean()) if n_sessions else float("nan"),
        "median_events_per_session": float(sessions["n_events"].median()) if n_sessions else float("nan"),
        "single_event_session_rate": safe_div((sessions["n_events"] <= 1).sum(), n_sessions),
        "product_view_session_rate": safe_div(sessions["has_view_item"].sum(), n_sessions) if n_sessions else float("nan"),
    }


def engagement_trend(sessions: pd.DataFrame, freq: str = "D") -> pd.DataFrame:
    """Sessions, active users, sessions/user and events/session per period."""
    if sessions.empty:
        return pd.DataFrame(columns=["period", "sessions", "active_users", "sessions_per_user", "events_per_session"])
    s = sessions.assign(period=period_start(sessions["session_date"], freq))
    g = s.groupby("period").agg(sessions=("session_id", "count"), active_users=("user_id", "nunique"),
                                events_per_session=("n_events", "mean")).reset_index()
    g["sessions_per_user"] = g["sessions"] / g["active_users"]
    return g


def sessions_per_user_distribution(sessions: pd.DataFrame) -> pd.Series:
    """Number of sessions each user had in scope (for a histogram)."""
    if sessions.empty:
        return pd.Series(dtype="int64", name="sessions")
    return sessions.groupby("user_id")["session_id"].count().rename("sessions")


def top_viewed_products(item_events: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Most viewed products with a simple view -> add-to-cart ratio.

    ``item_events`` is the ``event_items`` table (one row per event x item). "Views" counts
    ``view_item`` events. ``cart_per_view`` = add_to_cart events / view_item events for the
    product (an engagement ratio, not a session-level conversion rate).
    """
    cols = ["item_id", "item_name", "item_category", "views", "unique_viewers", "add_to_cart_events", "cart_per_view"]
    if item_events.empty:
        return pd.DataFrame(columns=cols)
    views = item_events[item_events["event_name"] == "view_item"]
    if views.empty:
        return pd.DataFrame(columns=cols)
    v = views.groupby(["item_id", "item_name", "item_category"]).agg(
        views=("event_id", "count"), unique_viewers=("user_id", "nunique")).reset_index()
    carts = item_events[item_events["event_name"] == "add_to_cart"].groupby("item_id")["event_id"].count()
    v["add_to_cart_events"] = v["item_id"].map(carts).fillna(0).astype(int)
    v["cart_per_view"] = v["add_to_cart_events"] / v["views"]
    return v.sort_values(["views", "item_id"], ascending=[False, True]).head(n).reset_index(drop=True)[cols]


def product_view_total(item_events: pd.DataFrame) -> int:
    """Total product views (``view_item`` events)."""
    if item_events.empty:
        return 0
    return int((item_events["event_name"] == "view_item").sum())
