"""Load and validate raw event data.

Expected input: a flattened Google Analytics 4 (GA4) BigQuery export, one row per
*event x item*, as CSV or gzipped CSV (see ``ingestion/bigquery_export.sql`` for the query that
produces it from the public ``bigquery-public-data.ga4_obfuscated_sample_ecommerce``
tables). Everything is read as text first and coerced explicitly in
``clean_data.py``, so a malformed cell can never change a column's dtype silently.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

import config

log = logging.getLogger(__name__)


class SchemaError(ValueError):
    """Raised when the raw data is missing required columns."""


def find_input_files(path: str | Path | None = None) -> list[Path]:
    """Resolve an input path (file or directory) to a list of CSV files.

    With no argument, prefer user-supplied files in ``data/raw`` and fall back to
    the clearly labelled synthetic sample.
    """
    if path is None:
        raw = sorted(p for p in config.RAW_DIR.glob("*.csv*") if "marketing_spend" not in p.name)
        if raw:
            return raw
        return [config.SYNTHETIC_SAMPLE_PATH]
    p = Path(path)
    if p.is_dir():
        files = sorted(x for x in p.glob("*.csv*") if "marketing_spend" not in x.name)
        if not files:
            raise FileNotFoundError(f"No CSV files found in {p}")
        return files
    if not p.exists():
        raise FileNotFoundError(f"Input file not found: {p}")
    return [p]


def validate_schema(df: pd.DataFrame) -> list[str]:
    """Raise ``SchemaError`` for missing required columns; return soft warnings."""
    missing = [c for c in config.REQUIRED_RAW_COLUMNS if c not in df.columns]
    if missing:
        raise SchemaError(
            f"Missing required column(s): {missing}. Found: {list(df.columns)}"
        )
    warnings = []
    for col in config.OPTIONAL_RAW_COLUMNS:
        if col not in df.columns:
            warnings.append(f"Optional column '{col}' absent; dependent metrics will be limited.")
    return warnings


def load_raw_events(path: str | Path | None = None) -> pd.DataFrame:
    """Read one or more CSV files into a single raw DataFrame (all text)."""
    files = find_input_files(path)
    frames = []
    for f in files:
        log.info("Reading %s", f)
        frame = pd.read_csv(f, dtype=str, keep_default_na=False, na_values=[""])
        frame.columns = [c.strip().lower() for c in frame.columns]
        frames.append(frame)
    raw = pd.concat(frames, ignore_index=True)
    for w in validate_schema(raw):
        log.warning(w)
    return raw


def read_source_metadata(path: str | Path | None = None) -> dict:
    """Provenance of the input: is it the synthetic demo or user-supplied data?

    A sidecar ``<file>.meta.json`` can declare ``{"is_synthetic": true, ...}``.
    Without one, files in ``data/raw`` are treated as user-supplied real data
    (we cannot verify that) and the shipped sample is treated as synthetic.
    """
    files = find_input_files(path)
    first = files[0]
    sidecar = first.with_name(first.name + ".meta.json")
    if sidecar.exists():
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        meta.setdefault("is_synthetic", False)
    elif first.resolve() == config.SYNTHETIC_SAMPLE_PATH.resolve():
        meta = {"is_synthetic": True, "description": "Synthetic demo data in GA4 export schema"}
    else:
        meta = {"is_synthetic": False, "description": "User-supplied export (provenance not verified)"}
    meta["files"] = [str(f.name) for f in files]
    return meta
