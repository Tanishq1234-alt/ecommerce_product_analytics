"""Module 4 - Revenue analytics.

Where revenue comes from
------------------------
* **Order revenue** = the ``purchase_revenue`` of the purchase event, taken **once per unique
  ``transaction_id``** (see ``ingestion/clean_data.py``). GA4 exports one row per item and
  tags can re-fire purchase events, so summing purchase rows would multiply revenue.
  If the event-level value is missing, the sum of ``price x quantity`` over the order's items
  is used instead.
* **Category / product revenue** = ``price x quantity`` per order item, so it reconciles to
  order revenue when the event value equals the item total (checked in the data-quality report).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analytics.common import period_start, safe_div


def revenue_kpis(orders: pd.DataFrame, n_users: int) -> dict:
    """Headline revenue metrics. ``n_users`` is the active-user denominator for revenue/user."""
    n_orders = int(orders["transaction_id"].nunique()) if not orders.empty else 0
    total = float(orders["revenue"].sum()) if n_orders else 0.0
    customers = int(orders["user_id"].nunique()) if n_orders else 0
    repeat_rev = float(orders.loc[orders["is_repeat_order"] == 1, "revenue"].sum()) if n_orders else 0.0
    return {
        "total_revenue": total,
        "orders": n_orders,
        "aov": safe_div(total, n_orders),
        "purchasing_customers": customers,
        "revenue_per_user": safe_div(total, n_users),
        "revenue_per_purchasing_customer": safe_div(total, customers),
        "repeat_purchase_revenue": repeat_rev,
        "repeat_revenue_share": safe_div(repeat_rev, total),
        "repeat_orders": int(orders["is_repeat_order"].sum()) if n_orders else 0,
    }


def revenue_trend(orders: pd.DataFrame, freq: str = "D", ma_window: int = 7) -> pd.DataFrame:
    """Revenue, orders and AOV per period, with a trailing moving average (daily data only)."""
    cols = ["period", "revenue", "orders", "aov", "revenue_ma"]
    if orders.empty:
        return pd.DataFrame(columns=cols)
    o = orders.assign(period=period_start(orders["order_date"], freq))
    g = o.groupby("period").agg(revenue=("revenue", "sum"), orders=("transaction_id", "nunique")).reset_index()
    full = pd.date_range(g["period"].min(), g["period"].max(),
                         freq={"D": "D", "W": "W-MON", "M": "MS"}[freq])
    g = g.set_index("period").reindex(full, fill_value=0).rename_axis("period").reset_index()
    g["aov"] = np.where(g["orders"] > 0, g["revenue"] / g["orders"].replace(0, np.nan), np.nan)
    g["revenue_ma"] = g["revenue"].rolling(ma_window, min_periods=1).mean() if freq == "D" else np.nan
    return g[cols]


def category_revenue(order_items: pd.DataFrame) -> pd.DataFrame:
    """Revenue, units, orders and share by product category, with cumulative share."""
    cols = ["item_category", "revenue", "units", "orders", "revenue_share", "cumulative_share"]
    if order_items.empty:
        return pd.DataFrame(columns=cols)
    g = order_items.groupby("item_category").agg(
        revenue=("item_revenue", "sum"), units=("quantity", "sum"),
        orders=("transaction_id", "nunique")).reset_index()
    g = g.sort_values("revenue", ascending=False).reset_index(drop=True)
    g["revenue_share"] = g["revenue"] / g["revenue"].sum()
    g["cumulative_share"] = g["revenue_share"].cumsum()
    return g[cols]


def top_products(order_items: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Top products by revenue."""
    cols = ["item_id", "item_name", "item_category", "revenue", "units", "orders", "revenue_share"]
    if order_items.empty:
        return pd.DataFrame(columns=cols)
    g = order_items.groupby(["item_id", "item_name", "item_category"]).agg(
        revenue=("item_revenue", "sum"), units=("quantity", "sum"),
        orders=("transaction_id", "nunique")).reset_index()
    g["revenue_share"] = g["revenue"] / g["revenue"].sum()
    return g.sort_values(["revenue", "item_id"], ascending=[False, True]).head(n).reset_index(drop=True)[cols]


def product_concentration(order_items: pd.DataFrame, top_share: float = 0.2) -> dict:
    """Share of revenue from the top ``top_share`` of revenue-generating products."""
    if order_items.empty:
        return {"products": 0, "top_n": 0, "top_share_of_products": top_share, "revenue_share": float("nan")}
    rev = order_items.groupby("item_id")["item_revenue"].sum().sort_values(ascending=False)
    k = max(1, int(np.ceil(len(rev) * top_share)))
    return {"products": int(len(rev)), "top_n": k, "top_share_of_products": top_share,
            "revenue_share": float(rev.head(k).sum() / rev.sum())}


def revenue_by_session_attribute(orders: pd.DataFrame, sessions: pd.DataFrame, dim: str) -> pd.DataFrame:
    """Order revenue grouped by an attribute of the session the order was placed in."""
    cols = [dim, "orders", "revenue", "aov", "revenue_share"]
    if orders.empty:
        return pd.DataFrame(columns=cols)
    m = orders.merge(sessions[["session_id", dim]], on="session_id", how="inner")
    g = m.groupby(dim).agg(orders=("transaction_id", "nunique"), revenue=("revenue", "sum")).reset_index()
    g["aov"] = g["revenue"] / g["orders"]
    g["revenue_share"] = g["revenue"] / g["revenue"].sum()
    return g.sort_values("revenue", ascending=False).reset_index(drop=True)[cols]
