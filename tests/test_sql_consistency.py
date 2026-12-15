"""The SQL queries must agree with the Python modules on the same data, and every query must run."""
import sqlite3

import pandas as pd
import pytest

from analytics import funnel_analysis as fa
from analytics import retention_analysis as ra
from analytics import revenue_analysis as rv
from analytics import user_analytics as ua
from database.connection import all_named_queries, init_schema, load_named_queries, run_named_query
from ingestion.pipeline import write_database


@pytest.fixture
def conn(cleaned):
    c = sqlite3.connect(":memory:")
    write_database(cleaned, {"is_synthetic": "true"}, conn=c)
    yield c
    c.close()


def test_at_least_fifteen_queries_and_all_run(conn):
    qs = all_named_queries()
    assert len(qs) >= 15
    for name in qs:
        run_named_query(conn, name)      # raises on any SQL error


def test_every_query_has_a_purpose_comment():
    """Each '-- name:' marker line must be followed by a '-- Purpose:' comment before the SQL starts."""
    import re
    from config import SQL_DIR
    for f in SQL_DIR.glob("*.sql"):
        text = f.read_text(encoding="utf-8")
        blocks = re.split(r"^--\s*name:\s*\w+\s*$", text, flags=re.MULTILINE)[1:]
        assert blocks, f.name
        for b in blocks:
            assert b.lstrip().startswith("-- Purpose:"), f"{f.name}: query without purpose comment"


def test_loader_parses_names():
    assert "dau" in load_named_queries("user_metrics.sql")


def test_sql_funnel_matches_python(conn, cleaned):
    sql = run_named_query(conn, "session_funnel")
    py = fa.funnel_table(cleaned.sessions)
    assert sql["sessions"].tolist() == py["count"].tolist()


def test_sql_dau_wau_mau_match_python(conn, cleaned):
    s = cleaned.sessions
    assert run_named_query(conn, "dau")["dau"].tolist() == ua.active_users_by_period(s, "D")["active_users"].tolist()
    assert run_named_query(conn, "wau")["wau"].tolist() == ua.active_users_by_period(s, "W")["active_users"].tolist()
    assert run_named_query(conn, "mau")["mau"].tolist() == ua.active_users_by_period(s, "M")["active_users"].tolist()


def test_sql_revenue_matches_python(conn, cleaned):
    k = rv.revenue_kpis(cleaned.orders, cleaned.sessions["user_id"].nunique())
    r = run_named_query(conn, "revenue_summary").iloc[0]
    assert r["total_revenue"] == pytest.approx(k["total_revenue"]) and r["orders"] == k["orders"]
    assert r["aov"] == pytest.approx(k["aov"]) and r["revenue_per_user"] == pytest.approx(k["revenue_per_user"])


def test_sql_retention_matches_python(conn, cleaned):
    act = ra.build_activity(cleaned.sessions)
    sql = run_named_query(conn, "day_n_retention").set_index("day_n")
    for n in (1, 7):
        py = ra.day_n_retention(act, cleaned.users, n)
        assert sql.loc[n, "eligible_users"] == py["eligible"] and sql.loc[n, "retained_users"] == py["retained"]
    assert 30 not in sql.index          # nobody is old enough: excluded, not scored as zero


def test_sql_repeat_purchase_and_new_returning(conn, cleaned):
    assert run_named_query(conn, "repeat_purchase_rate").iloc[0]["repeat_purchase_rate"] == 1.0
    nr = run_named_query(conn, "new_vs_returning_daily")
    py = ua.new_vs_returning(cleaned.sessions, cleaned.users)
    assert nr["new_users"].tolist() == py["new_users"].tolist()
    assert nr["returning_users"].tolist() == py["returning_users"].tolist()
