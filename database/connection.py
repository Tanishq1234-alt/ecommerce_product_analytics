"""SQLite connection helpers and a tiny loader for the named queries in ``sql/``.

Query files use a ``-- name: <query_name>`` marker line before every query, so
each file is both readable documentation and machine-loadable.
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Mapping

import pandas as pd

import config


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection (``:memory:`` is accepted for tests)."""
    target = str(db_path) if db_path is not None else str(config.DB_PATH)
    return sqlite3.connect(target)


@contextmanager
def connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


def init_schema(conn: sqlite3.Connection) -> None:
    """(Re)create all tables from ``database/schema.sql``."""
    conn.executescript(config.SCHEMA_PATH.read_text(encoding="utf-8"))


def read_table(conn: sqlite3.Connection, table: str) -> pd.DataFrame:
    return pd.read_sql_query(f"SELECT * FROM {table}", conn)


def run_query(conn: sqlite3.Connection, sql: str, params: Mapping | tuple | None = None) -> pd.DataFrame:
    return pd.read_sql_query(sql, conn, params=params)


_NAME_RE = re.compile(r"^--\s*name:\s*(\w+)\s*$", re.MULTILINE)


def load_named_queries(sql_file: str | Path) -> dict[str, str]:
    """Parse a ``.sql`` file into ``{query_name: sql_text}``."""
    path = Path(sql_file)
    if not path.is_absolute():
        path = config.SQL_DIR / path
    text = path.read_text(encoding="utf-8")
    matches = list(_NAME_RE.finditer(text))
    queries: dict[str, str] = {}
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        queries[m.group(1)] = text[m.end():end].strip().rstrip(";")
    return queries


def all_named_queries() -> dict[str, tuple[str, str]]:
    """Return ``{query_name: (file_name, sql)}`` for every file in ``sql/``."""
    out: dict[str, tuple[str, str]] = {}
    for f in sorted(config.SQL_DIR.glob("*.sql")):
        for name, sql in load_named_queries(f).items():
            out[name] = (f.name, sql)
    return out


def run_named_query(conn: sqlite3.Connection, name: str, params=None) -> pd.DataFrame:
    queries = all_named_queries()
    if name not in queries:
        raise KeyError(f"Unknown query '{name}'. Available: {sorted(queries)}")
    return run_query(conn, queries[name][1], params)
