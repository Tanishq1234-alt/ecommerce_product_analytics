"""Central configuration: paths, analytical constants and the visual palette.

Everything that is a *methodological choice* (funnel stages, churn window,
significance level, channel grouping rules) lives here so it is documented in one
place and can be changed without touching the analytics code.
"""
from __future__ import annotations

from pathlib import Path

# --------------------------------------------------------------------------- #
# Paths (pathlib only, so the project runs unchanged on Windows)
# --------------------------------------------------------------------------- #
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
SAMPLE_DIR = DATA_DIR / "sample"
SQL_DIR = ROOT / "sql"
SCHEMA_PATH = ROOT / "database" / "schema.sql"

DB_PATH = PROCESSED_DIR / "analytics.db"
QUALITY_REPORT_PATH = PROCESSED_DIR / "data_quality_report.json"
SYNTHETIC_SAMPLE_PATH = SAMPLE_DIR / "synthetic_ga4_events.csv.gz"
MARKETING_SPEND_PATH = RAW_DIR / "marketing_spend.csv"  # optional: channel, date, spend

# --------------------------------------------------------------------------- #
# Raw schema (flattened GA4 BigQuery export, one row per event x item)
# --------------------------------------------------------------------------- #
REQUIRED_RAW_COLUMNS = [
    "event_date",
    "event_timestamp",
    "event_name",
    "user_pseudo_id",
    "ga_session_id",
]
OPTIONAL_RAW_COLUMNS = [
    "device_category",
    "country",
    "source",
    "medium",
    "transaction_id",
    "purchase_revenue",
    "item_id",
    "item_name",
    "item_category",
    "price",
    "quantity",
]
RAW_COLUMNS = REQUIRED_RAW_COLUMNS + OPTIONAL_RAW_COLUMNS

# Strings that mean "no value" in GA4 exports.
NULL_TOKENS = {"", "nan", "none", "null", "(not set)", "(not provided)", "<na>"}

# --------------------------------------------------------------------------- #
# Funnel definition (session level, cumulative - see docs/analytical_methodology.md)
# --------------------------------------------------------------------------- #
FUNNEL_STAGES = [
    ("session_start", "Session start"),
    ("view_item", "Product view"),
    ("add_to_cart", "Add to cart"),
    ("begin_checkout", "Begin checkout"),
    ("purchase", "Purchase"),
]

# --------------------------------------------------------------------------- #
# Analytical constants
# --------------------------------------------------------------------------- #
CHURN_WINDOW_DAYS = 30      # a user is churned after this many days without a session
ALPHA = 0.05                # significance threshold for hypothesis tests
DEFAULT_POWER = 0.80
RETENTION_DAYS = (1, 7, 30)

# --------------------------------------------------------------------------- #
# Visual palette (colour-blind safe categorical colours + one brand accent)
# --------------------------------------------------------------------------- #
PALETTE = {
    "primary": "#4F46E5",
    "primary_light": "#C7D2FE",
    "positive": "#059669",
    "negative": "#DC2626",
    "warning": "#D97706",
    "text": "#111827",
    "muted": "#6B7280",
    "grid": "#E5E7EB",
    "surface": "#FFFFFF",
    "background": "#F8FAFC",
}
CATEGORICAL = [
    "#4F46E5", "#0891B2", "#D97706", "#059669",
    "#DB2777", "#7C3AED", "#65A30D", "#475569",
]
