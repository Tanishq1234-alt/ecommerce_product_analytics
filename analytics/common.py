"""Small shared helpers used by every analytics module."""
from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd
from scipy import stats


def safe_div(num, den):
    """Division that returns NaN instead of raising / returning inf on a zero denominator."""
    try:
        return float(num) / float(den) if den not in (0, None) and not pd.isna(den) else float("nan")
    except (TypeError, ValueError, ZeroDivisionError):
        return float("nan")


def to_date(series: pd.Series) -> pd.Series:
    """Parse a text/date column to midnight datetimes (idempotent)."""
    return pd.to_datetime(series).dt.normalize()


def period_start(dates: pd.Series, freq: str) -> pd.Series:
    """First day of the day ('D'), ISO week starting Monday ('W') or month ('M') of each date."""
    d = to_date(dates)
    if freq == "D":
        return d
    if freq == "W":
        return d - pd.to_timedelta(d.dt.weekday, unit="D")
    if freq == "M":
        return d.dt.to_period("M").dt.start_time
    raise ValueError(f"freq must be 'D', 'W' or 'M', got {freq!r}")


def apply_filters(
    sessions: pd.DataFrame,
    start=None,
    end=None,
    devices: Iterable[str] | None = None,
    countries: Iterable[str] | None = None,
    channels: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Filter sessions by date range (inclusive) and categorical attributes.

    ``None`` means "no restriction"; an explicitly empty list yields an empty frame.
    """
    out = sessions.copy()
    out["session_date"] = to_date(out["session_date"])
    if start is not None:
        out = out[out["session_date"] >= pd.Timestamp(start)]
    if end is not None:
        out = out[out["session_date"] <= pd.Timestamp(end)]
    if devices is not None:
        out = out[out["device_category"].isin(list(devices))]
    if countries is not None:
        out = out[out["country"].isin(list(countries))]
    if channels is not None:
        out = out[out["channel"].isin(list(channels))]
    return out


def wilson_interval(successes: float, n: float, alpha: float = 0.05) -> tuple[float, float]:
    """Wilson score interval for a proportion (well behaved for small n / extreme p)."""
    if n is None or n <= 0:
        return (float("nan"), float("nan"))
    z = stats.norm.ppf(1 - alpha / 2)
    p = successes / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (float(max(0.0, centre - half)), float(min(1.0, centre + half)))
