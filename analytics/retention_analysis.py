"""Module 3 - Customer retention, cohorts, repeat purchase and churn.

Definitions
-----------
* **Activity** = a (user, day) pair with at least one session.
* **Cohort** = the period (day / ISO week / month) of a user's first-ever active day.
* **Day-N retention** (classic / "exact day"): among users whose cohort day + N is on or
  before the last day of data (so they could have been observed), the share who were
  active *on exactly* cohort day + N. Users who are not yet old enough are excluded from
  both numerator and denominator - they are never counted as "not retained".
* **Period cohort retention** (week / month): share of the cohort active in period
  ``cohort + k``. The final, partially observed period is kept but should be read with care;
  periods that have not started yet are blank.
* **Repeat purchase rate** = customers with >= 2 orders / customers with >= 1 order.
* **Returning customer %** = customers with >= 1 *non-first* order in scope / customers with
  >= 1 order in scope, where order order is counted over the customer's full history
  (``orders.order_number``). On the full date range it equals the repeat purchase rate; on
  a narrower window it also captures buyers who were already repeat customers.
* **Churn** = a user is *churned* if they have had no session in the last ``window`` days of
  data. Only users first seen at least ``window`` days before the end of data are eligible
  (newer users have not had a full window in which to churn).
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np
import pandas as pd

import config
from analytics.common import period_start, safe_div, to_date


class CohortResult(NamedTuple):
    matrix: pd.DataFrame   # index: cohort start date, columns: period offset, values: retention 0-1 (NaN = not observable)
    sizes: pd.Series       # cohort size per cohort start date


def build_activity(sessions: pd.DataFrame) -> pd.DataFrame:
    """Distinct (user_id, date) activity pairs from sessions."""
    if sessions.empty:
        return pd.DataFrame({"user_id": pd.Series(dtype="object"), "date": pd.Series(dtype="datetime64[ns]")})
    return (sessions.assign(date=to_date(sessions["session_date"]))[["user_id", "date"]]
            .drop_duplicates().reset_index(drop=True))


def _prep_users(users: pd.DataFrame) -> pd.DataFrame:
    u = users[["user_id", "first_seen_date"]].copy()
    u["first_seen_date"] = to_date(u["first_seen_date"])
    return u


def _day_n_frame(activity: pd.DataFrame, users: pd.DataFrame, n: int, as_of: pd.Timestamp) -> pd.DataFrame:
    """One row per *eligible* user with a boolean ``retained`` flag for exact day N."""
    u = _prep_users(users)
    u = u[u["first_seen_date"] + pd.Timedelta(days=n) <= as_of].copy()
    u["target"] = u["first_seen_date"] + pd.Timedelta(days=n)
    hit = activity.rename(columns={"date": "target"}).assign(retained=True)
    u = u.merge(hit, on=["user_id", "target"], how="left")
    u["retained"] = u["retained"].fillna(False).astype(bool)
    return u


def _as_of(activity: pd.DataFrame, as_of) -> pd.Timestamp | None:
    if as_of is not None:
        return pd.Timestamp(as_of).normalize()
    return activity["date"].max() if not activity.empty else None


def day_n_retention(activity: pd.DataFrame, users: pd.DataFrame, n: int, as_of=None) -> dict:
    """Exact day-N retention. ``rate`` is NaN when no user is old enough to be observed."""
    as_of = _as_of(activity, as_of)
    if as_of is None or users.empty:
        return {"n": n, "eligible": 0, "retained": 0, "rate": float("nan")}
    f = _day_n_frame(activity, users, n, as_of)
    eligible, retained = len(f), int(f["retained"].sum())
    return {"n": n, "eligible": eligible, "retained": retained, "rate": safe_div(retained, eligible)}


def retention_curve(activity: pd.DataFrame, users: pd.DataFrame, max_day: int = 30, as_of=None) -> pd.DataFrame:
    """Average retention for day 0..max_day (each day uses only users old enough for it)."""
    rows = [day_n_retention(activity, users, n, as_of) for n in range(0, max_day + 1)]
    return pd.DataFrame(rows).rename(columns={"n": "day"})[["day", "eligible", "retained", "rate"]]


def retention_trend(activity: pd.DataFrame, users: pd.DataFrame, n: int, freq: str = "W", as_of=None) -> pd.DataFrame:
    """Day-N retention for each weekly / monthly signup cohort."""
    cols = ["cohort", "eligible", "retained", "rate"]
    as_of = _as_of(activity, as_of)
    if as_of is None or users.empty:
        return pd.DataFrame(columns=cols)
    f = _day_n_frame(activity, users, n, as_of)
    if f.empty:
        return pd.DataFrame(columns=cols)
    f["cohort"] = period_start(f["first_seen_date"], freq)
    g = f.groupby("cohort").agg(eligible=("user_id", "count"), retained=("retained", "sum")).reset_index()
    g["rate"] = g["retained"] / g["eligible"]
    return g[cols]


def _offsets(act_period: pd.Series, cohort: pd.Series, freq: str) -> pd.Series:
    if freq == "D":
        return (act_period - cohort).dt.days
    if freq == "W":
        return (act_period - cohort).dt.days // 7
    return (act_period.dt.year - cohort.dt.year) * 12 + (act_period.dt.month - cohort.dt.month)


def cohort_retention_matrix(activity: pd.DataFrame, users: pd.DataFrame, freq: str = "W",
                            as_of=None, max_periods: int | None = None) -> CohortResult:
    """Cohort x period-offset retention matrix (fractions 0-1; NaN where not yet observable)."""
    empty = CohortResult(pd.DataFrame(), pd.Series(dtype="int64", name="cohort_size"))
    as_of = _as_of(activity, as_of)
    if as_of is None or users.empty:
        return empty
    u = _prep_users(users)
    u["cohort"] = period_start(u["first_seen_date"], freq)
    sizes = u.groupby("cohort")["user_id"].count().rename("cohort_size")

    a = activity.merge(u[["user_id", "cohort"]], on="user_id", how="inner")
    a["act_period"] = period_start(a["date"], freq)
    a["offset"] = _offsets(a["act_period"], a["cohort"], freq)
    a = a[a["offset"] >= 0].drop_duplicates(["user_id", "act_period"])
    counts = a.groupby(["cohort", "offset"])["user_id"].nunique().unstack(fill_value=0)

    last_period = period_start(pd.Series([as_of]), freq).iloc[0]
    max_off_by_cohort = pd.Series(
        _offsets(pd.Series([last_period] * len(sizes)), pd.Series(sizes.index), freq).values, index=sizes.index)
    top = int(max_off_by_cohort.max())
    if max_periods is not None:
        top = min(top, max_periods)
    counts = counts.reindex(index=sizes.index, columns=range(0, top + 1), fill_value=0)
    matrix = counts.div(sizes, axis=0).astype(float)
    for cohort, max_off in max_off_by_cohort.items():
        if max_off + 1 <= top:
            matrix.loc[cohort, matrix.columns > max_off] = np.nan
    return CohortResult(matrix, sizes)


# --------------------------------------------------------------------------- #
# Repeat purchase
# --------------------------------------------------------------------------- #
def repeat_purchase_rate(orders: pd.DataFrame) -> dict:
    """Share of purchasing customers with >= 2 orders."""
    if orders.empty:
        return {"customers": 0, "repeat_customers": 0, "rate": float("nan")}
    per = orders.groupby("user_id")["transaction_id"].nunique()
    return {"customers": int(len(per)), "repeat_customers": int((per >= 2).sum()),
            "rate": safe_div((per >= 2).sum(), len(per))}


def returning_customer_pct(orders: pd.DataFrame) -> dict:
    """Share of purchasing customers (in scope) with at least one non-first-ever order in scope."""
    if orders.empty:
        return {"customers": 0, "returning_customers": 0, "pct": float("nan")}
    per = orders.groupby("user_id")["order_number"].max()
    return {"customers": int(len(per)), "returning_customers": int((per > 1).sum()),
            "pct": safe_div((per > 1).sum(), len(per))}


def purchase_frequency_distribution(orders: pd.DataFrame) -> pd.DataFrame:
    """Customers by number of orders placed."""
    if orders.empty:
        return pd.DataFrame(columns=["orders", "customers", "share"])
    per = orders.groupby("user_id")["transaction_id"].nunique()
    d = per.value_counts().sort_index().rename_axis("orders").reset_index(name="customers")
    d["share"] = d["customers"] / d["customers"].sum()
    return d


def days_between_orders(orders: pd.DataFrame) -> pd.Series:
    """Days between consecutive orders of the same customer."""
    if orders.empty:
        return pd.Series(dtype="float64", name="days_between_orders")
    o = orders.assign(ts=pd.to_datetime(orders["order_ts"])).sort_values(["user_id", "ts"])
    gaps = o.groupby("user_id")["ts"].diff().dropna().dt.total_seconds() / 86400
    return gaps.rename("days_between_orders")


# --------------------------------------------------------------------------- #
# Churn
# --------------------------------------------------------------------------- #
def churn_summary(users: pd.DataFrame, as_of, window: int = config.CHURN_WINDOW_DAYS) -> dict:
    """User churn: no session in the last ``window`` days, among users old enough to be judged."""
    as_of = pd.Timestamp(as_of).normalize()
    if users.empty:
        return {"window": window, "eligible": 0, "churned": 0, "active": 0, "churn_rate": float("nan")}
    u = users.assign(first=to_date(users["first_seen_date"]), last=to_date(users["last_seen_date"]))
    cutoff = as_of - pd.Timedelta(days=window)
    eligible = u[u["first"] <= cutoff]
    churned = int((eligible["last"] <= cutoff).sum())
    return {"window": window, "eligible": int(len(eligible)), "churned": churned,
            "active": int(len(eligible) - churned), "churn_rate": safe_div(churned, len(eligible))}


def churn_by_dimension(users: pd.DataFrame, as_of, dim: str = "acquisition_channel",
                       window: int = config.CHURN_WINDOW_DAYS) -> pd.DataFrame:
    """Churn rate per acquisition attribute (channel, device, country)."""
    cols = [dim, "eligible", "churned", "churn_rate"]
    rows = [{dim: v, **{k: s[k] for k in ("eligible", "churned", "churn_rate")}}
            for v, grp in users.groupby(dim) for s in [churn_summary(grp, as_of, window)]]
    if not rows:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(rows)[cols].sort_values("churn_rate", ascending=False).reset_index(drop=True)


def customer_churn(orders: pd.DataFrame, as_of, window: int = config.CHURN_WINDOW_DAYS) -> dict:
    """Customer churn: purchasers whose last order is >= ``window`` days before the end of data.

    Only customers whose first order is at least ``window`` days old are eligible.
    """
    as_of = pd.Timestamp(as_of).normalize()
    if orders.empty:
        return {"window": window, "eligible": 0, "lapsed": 0, "lapse_rate": float("nan")}
    d = orders.assign(date=to_date(orders["order_date"]))
    per = d.groupby("user_id")["date"].agg(first="min", last="max")
    cutoff = as_of - pd.Timedelta(days=window)
    eligible = per[per["first"] <= cutoff]
    lapsed = int((eligible["last"] <= cutoff).sum())
    return {"window": window, "eligible": int(len(eligible)), "lapsed": lapsed,
            "lapse_rate": safe_div(lapsed, len(eligible))}
