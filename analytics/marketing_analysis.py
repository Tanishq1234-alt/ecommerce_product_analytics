"""Module 5 - Marketing channel analytics.

Two complementary views (they answer different questions):

1. **Session channel** - the channel of the session in which the activity happened.
   Answers "which traffic converts *right now*?" (sessions, purchases, conversion, revenue).
2. **Acquisition channel (first touch)** - the channel of a user's *first* session.
   Answers "which channels bring *valuable users*?" (users, purchasers, ARPU, repeat buyers).
   Revenue is *to date* (all of the acquired users' orders in the data), not a fixed-window LTV,
   so channels acquiring users earlier have had longer to generate revenue.

CAC and ROAS need marketing spend, which the GA4 sample does not contain. They are only
computed if the caller supplies a spend table; otherwise ``SPEND_UNAVAILABLE_MESSAGE`` is shown.
"""
from __future__ import annotations

import pandas as pd

from analytics.common import safe_div

SPEND_UNAVAILABLE_MESSAGE = (
    "CAC and ROAS are not calculated: the GA4 e-commerce sample contains no marketing spend or "
    "cost data. To enable them, provide data/raw/marketing_spend.csv with columns "
    "channel,spend (total spend per channel for the analysed period, same currency as revenue; channel names must match "
    "the acquisition channels shown above)."
)


def session_channel_performance(sessions: pd.DataFrame, orders: pd.DataFrame) -> pd.DataFrame:
    """Sessions, users, purchases, conversion and revenue by the *session's* channel."""
    cols = ["channel", "users", "sessions", "purchases", "purchasing_sessions", "conversion_rate",
            "revenue", "revenue_per_session", "aov"]
    if sessions.empty:
        return pd.DataFrame(columns=cols)
    base = sessions.groupby("channel").agg(
        users=("user_id", "nunique"), sessions=("session_id", "count"),
        purchasing_sessions=("has_purchase", "sum")).reset_index()
    if orders.empty:
        base["purchases"] = 0
        base["revenue"] = 0.0
    else:
        o = orders.merge(sessions[["session_id", "channel"]], on="session_id", how="inner")
        og = o.groupby("channel").agg(purchases=("transaction_id", "nunique"), revenue=("revenue", "sum")).reset_index()
        base = base.merge(og, on="channel", how="left").fillna({"purchases": 0, "revenue": 0.0})
    base["purchases"] = base["purchases"].astype(int)
    base["conversion_rate"] = base["purchasing_sessions"] / base["sessions"]
    base["revenue_per_session"] = base["revenue"] / base["sessions"]
    base["aov"] = base.apply(lambda r: safe_div(r["revenue"], r["purchases"]), axis=1)
    return base.sort_values("revenue", ascending=False).reset_index(drop=True)[cols]


def acquisition_channel_performance(users: pd.DataFrame, orders: pd.DataFrame) -> pd.DataFrame:
    """Value of users by *first-touch* channel (revenue is to date)."""
    cols = ["acquisition_channel", "users", "purchasers", "user_conversion_rate", "orders", "revenue",
            "arpu", "revenue_per_purchaser", "repeat_purchasers", "repeat_purchaser_share",
            "share_of_users", "share_of_revenue"]
    if users.empty:
        return pd.DataFrame(columns=cols)
    base = users.groupby("acquisition_channel").agg(users=("user_id", "nunique")).reset_index()
    o = orders[orders["user_id"].isin(users["user_id"])] if not orders.empty else orders
    if o.empty:
        for c in ("purchasers", "orders", "repeat_purchasers"):
            base[c] = 0
        base["revenue"] = 0.0
    else:
        o = o.merge(users[["user_id", "acquisition_channel"]], on="user_id", how="inner")
        per_user = o.groupby(["acquisition_channel", "user_id"]).agg(
            n=("transaction_id", "nunique"), rev=("revenue", "sum")).reset_index()
        g = per_user.groupby("acquisition_channel").agg(
            purchasers=("user_id", "nunique"), orders=("n", "sum"), revenue=("rev", "sum"),
            repeat_purchasers=("n", lambda s: int((s >= 2).sum()))).reset_index()
        base = base.merge(g, on="acquisition_channel", how="left").fillna(0)
    for c in ("purchasers", "orders", "repeat_purchasers"):
        base[c] = base[c].astype(int)
    base["user_conversion_rate"] = base["purchasers"] / base["users"]
    base["arpu"] = base["revenue"] / base["users"]
    base["revenue_per_purchaser"] = base.apply(lambda r: safe_div(r["revenue"], r["purchasers"]), axis=1)
    base["repeat_purchaser_share"] = base.apply(lambda r: safe_div(r["repeat_purchasers"], r["purchasers"]), axis=1)
    base["share_of_users"] = base["users"] / base["users"].sum()
    total_rev = base["revenue"].sum()
    base["share_of_revenue"] = base["revenue"] / total_rev if total_rev else 0.0
    return base.sort_values("arpu", ascending=False).reset_index(drop=True)[cols]


def cac_roas(acquisition_perf: pd.DataFrame, spend: pd.DataFrame | None) -> pd.DataFrame | None:
    """CAC = spend / new users; ROAS = revenue / spend. Returns None when spend is unavailable.

    ``spend`` must have columns ``channel`` and ``spend`` (one row per channel).
    """
    if spend is None or spend.empty or "channel" not in spend.columns or "spend" not in spend.columns:
        return None
    s = spend.groupby("channel", as_index=False)["spend"].sum()
    m = acquisition_perf.merge(s, left_on="acquisition_channel", right_on="channel", how="inner")
    if m.empty:
        return None
    m["cac"] = m.apply(lambda r: safe_div(r["spend"], r["users"]), axis=1)
    m["roas"] = m.apply(lambda r: safe_div(r["revenue"], r["spend"]), axis=1)
    return m[["acquisition_channel", "spend", "users", "revenue", "cac", "roas"]]
