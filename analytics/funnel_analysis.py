"""Module 2 - Conversion funnel analysis.

Methodology (also in docs/analytical_methodology.md)
----------------------------------------------------
* Unit of analysis: the **session** (``level="session"``) or the **user** (``level="user"``,
  a user reaches a stage if *any* of their sessions did).
* Stage 1 "Session start" = every session. Stages 2-5 are flagged from the session's events.
* The funnel is **cumulative**: a session counts at stage k only if it also reached
  stages 1..k-1. Counts are therefore monotonically non-increasing and every step
  conversion is in [0, 1] - even when tracking is imperfect (e.g. a purchase logged
  without a begin_checkout event).
* Step conversion = count(k) / count(k-1). Drop-off = 1 - step conversion.
  Overall conversion = count(purchase) / count(session start).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config
from analytics.common import period_start, safe_div, wilson_interval

STAGE_KEYS = [k for k, _ in config.FUNNEL_STAGES]
STAGE_LABELS = dict(config.FUNNEL_STAGES)
FLAG_COLS = [f"has_{k}" for k in STAGE_KEYS]
TABLE_COLS = ["stage", "label", "count", "step_conversion", "step_dropoff", "pct_of_start"]


def _cumulative_flags(sessions: pd.DataFrame, level: str) -> pd.DataFrame:
    if level == "session":
        flags = sessions[FLAG_COLS]
    elif level == "user":
        flags = sessions.groupby("user_id")[FLAG_COLS].max()
    else:
        raise ValueError("level must be 'session' or 'user'")
    return flags.astype(int).cumprod(axis=1)


def funnel_table(sessions: pd.DataFrame, level: str = "session") -> pd.DataFrame:
    """Stage counts with step conversion, drop-off and share of the top of the funnel."""
    if sessions.empty:
        counts = pd.Series(0, index=FLAG_COLS)
    else:
        counts = _cumulative_flags(sessions, level).sum()
    rows = []
    prev = None
    top = counts.iloc[0]
    for key, col in zip(STAGE_KEYS, FLAG_COLS):
        c = int(counts[col])
        step = safe_div(c, prev) if prev is not None else float("nan")
        rows.append({
            "stage": key, "label": STAGE_LABELS[key], "count": c,
            "step_conversion": step,
            "step_dropoff": (1 - step) if not np.isnan(step) else float("nan"),
            "pct_of_start": safe_div(c, top),
        })
        prev = c
    return pd.DataFrame(rows, columns=TABLE_COLS)


def overall_conversion(sessions: pd.DataFrame, level: str = "session") -> float:
    """Purchase count / session-start count under the cumulative definition."""
    t = funnel_table(sessions, level)
    return float(t["pct_of_start"].iloc[-1])


def biggest_dropoff(table: pd.DataFrame) -> dict | None:
    """The transition with the highest relative drop-off (plus the one losing most sessions)."""
    full = table.reset_index(drop=True)
    if full.empty or full["count"].iloc[0] == 0:
        return None
    best = None
    lost_best = None
    for i in range(1, len(full)):
        rate = full.loc[i, "step_dropoff"]
        lost = int(full.loc[i - 1, "count"] - full.loc[i, "count"])
        rec = {
            "from_stage": full.loc[i - 1, "label"], "to_stage": full.loc[i, "label"],
            "dropoff_rate": float(rate), "lost": lost, "from_count": int(full.loc[i - 1, "count"]),
        }
        if not np.isnan(rate) and (best is None or rate > best["dropoff_rate"]):
            best = rec
        if lost_best is None or lost > lost_best["lost"]:
            lost_best = rec
    if best is None:
        return None
    best = dict(best)
    best["largest_absolute_loss"] = lost_best
    return best


def funnel_by_dimension(sessions: pd.DataFrame, dim: str) -> pd.DataFrame:
    """Session funnel for each value of ``dim`` (device_category, channel, country...)."""
    if sessions.empty:
        return pd.DataFrame(columns=[dim] + TABLE_COLS)
    frames = []
    for value, grp in sessions.groupby(dim):
        t = funnel_table(grp, "session")
        t.insert(0, dim, value)
        frames.append(t)
    return pd.concat(frames, ignore_index=True)


def conversion_by_dimension(sessions: pd.DataFrame, dim: str, alpha: float = config.ALPHA) -> pd.DataFrame:
    """Session conversion rate (+ Wilson CI) by ``dim``, sorted best first."""
    cols = [dim, "sessions", "purchasing_sessions", "conversion_rate", "ci_low", "ci_high"]
    if sessions.empty:
        return pd.DataFrame(columns=cols)
    g = sessions.groupby(dim).agg(sessions=("session_id", "count"),
                                  purchasing_sessions=("has_purchase", "sum")).reset_index()
    g["conversion_rate"] = g["purchasing_sessions"] / g["sessions"]
    ci = [wilson_interval(s, n, alpha) for s, n in zip(g["purchasing_sessions"], g["sessions"])]
    g["ci_low"] = [c[0] for c in ci]
    g["ci_high"] = [c[1] for c in ci]
    return g.sort_values("conversion_rate", ascending=False).reset_index(drop=True)[cols]


def conversion_trend(sessions: pd.DataFrame, freq: str = "W") -> pd.DataFrame:
    """Session conversion rate over time."""
    if sessions.empty:
        return pd.DataFrame(columns=["period", "sessions", "purchasing_sessions", "conversion_rate"])
    s = sessions.assign(period=period_start(sessions["session_date"], freq))
    g = s.groupby("period").agg(sessions=("session_id", "count"),
                                purchasing_sessions=("has_purchase", "sum")).reset_index()
    g["conversion_rate"] = g["purchasing_sessions"] / g["sessions"]
    return g
