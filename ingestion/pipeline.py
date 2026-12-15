"""End-to-end ingestion: raw CSV -> cleaned tables -> SQLite database.

Usage:
    python -m ingestion.pipeline                      # data/raw/*.csv, else synthetic sample
    python -m ingestion.pipeline --input path\\to\\export.csv
"""
from __future__ import annotations

import argparse
import json
import logging
import sqlite3
from pathlib import Path

import pandas as pd

import config
from database.connection import get_connection, init_schema
from ingestion.clean_data import CleanResult, clean_events
from ingestion.load_data import load_raw_events, read_source_metadata

log = logging.getLogger(__name__)


def write_database(result: CleanResult, meta: dict, db_path: str | Path | None = None,
                   conn: sqlite3.Connection | None = None) -> None:
    """Persist cleaned tables. Pass ``conn`` to write into an existing (e.g. in-memory) DB."""
    own = conn is None
    if own:
        Path(db_path or config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        conn = get_connection(db_path)
    try:
        init_schema(conn)
        for name in ("events", "event_items", "sessions", "users", "orders", "order_items"):
            frame = getattr(result, name)
            frame.to_sql(name, conn, if_exists="append", index=False)
        pd.DataFrame(
            [(k, json.dumps(v) if not isinstance(v, str) else v) for k, v in meta.items()],
            columns=["key", "value"],
        ).to_sql("data_source", conn, if_exists="append", index=False)
        conn.commit()
    finally:
        if own:
            conn.close()


def run_pipeline(input_path: str | Path | None = None, db_path: str | Path | None = None) -> CleanResult:
    raw = load_raw_events(input_path)
    meta = read_source_metadata(input_path)
    result = clean_events(raw)
    meta["quality_summary"] = result.quality
    write_database(result, meta, db_path)
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    config.QUALITY_REPORT_PATH.write_text(
        json.dumps({"source": meta, "quality": result.quality}, indent=2, default=str), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Build the analytics database from a raw GA4 export.")
    ap.add_argument("--input", type=Path, default=None, help="CSV file or directory (default: data/raw, else sample)")
    ap.add_argument("--db", type=Path, default=None, help="SQLite output path")
    args = ap.parse_args(argv)
    result = run_pipeline(args.input, args.db)
    q = result.quality
    print("\nPipeline complete")
    for k in ("rows_raw", "events_clean", "sessions", "users", "orders", "date_min", "date_max"):
        print(f"  {k:<22} {q.get(k)}")
    print(f"  database               {args.db or config.DB_PATH}")


if __name__ == "__main__":
    main()
