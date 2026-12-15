"""User, revenue and marketing metrics against hand-computed answers (see conftest scenario)."""
import math

import pandas as pd
import pytest

from analytics import marketing_analysis as ma
from analytics import revenue_analysis as rv
from analytics import user_analytics as ua
from analytics.common import apply_filters, safe_div, wilson_interval


def test_dau_wau_mau(cleaned):
    s = cleaned.sessions
    dau = ua.active_users_by_period(s, "D").set_index("period")["active_users"]
    assert dau[pd.Timestamp("2021-01-01")] == 2      # A and B
    assert dau[pd.Timestamp("2021-01-02")] == 2      # A and C
    assert dau[pd.Timestamp("2021-01-03")] == 1      # D
    wau = ua.active_users_by_period(s, "W").set_index("period")["active_users"]
    assert wau[pd.Timestamp("2020-12-28")] == 4      # week of Mon 12-28 covers 01-01..01-03
    assert wau[pd.Timestamp("2021-01-04")] == 1      # A on 01-08
    mau = ua.active_users_by_period(s, "M")
    assert mau["active_users"].tolist() == [4]       # MAU counts each user once, not the sum of DAU (=6)


def test_new_vs_returning(cleaned):
    nr = ua.new_vs_returning(cleaned.sessions, cleaned.users).set_index("date")
    assert nr.loc[pd.Timestamp("2021-01-01"), ["new_users", "returning_users"]].tolist() == [2, 0]
    assert nr.loc[pd.Timestamp("2021-01-02"), ["new_users", "returning_users"]].tolist() == [1, 1]   # C new, A returning
    assert nr.loc[pd.Timestamp("2021-01-08"), ["new_users", "returning_users"]].tolist() == [0, 1]


def test_new_vs_returning_survives_date_filter(cleaned):
    """Filtering to later dates must not relabel existing users as new."""
    s = apply_filters(cleaned.sessions, start="2021-01-08")
    nr = ua.new_vs_returning(s, cleaned.users)
    assert nr["new_users"].sum() == 0 and nr["returning_users"].sum() == 1


def test_engagement_summary(cleaned):
    e = ua.engagement_summary(cleaned.sessions)
    assert e["sessions"] == 6 and e["users"] == 4
    assert e["sessions_per_user"] == pytest.approx(1.5)
    # events per session: s1=5 (session_start, view, cart, checkout, purchase), s2=2, s3=5, s4=3, s5=2, s6=1 -> 18/6
    assert e["events_per_session"] == pytest.approx(3.0)


def test_product_views_and_top_products(cleaned):
    assert ua.product_view_total(cleaned.event_items) == 5
    top = ua.top_viewed_products(cleaned.event_items, 3)
    assert top.iloc[0]["item_id"] == "P1" and top.iloc[0]["views"] == 2   # A s1 and B s4
    assert top.iloc[0]["add_to_cart_events"] == 2


def test_revenue_kpis(cleaned):
    k = rv.revenue_kpis(cleaned.orders, n_users=4)
    assert k["total_revenue"] == 80 and k["orders"] == 2
    assert k["aov"] == pytest.approx(40)
    assert k["revenue_per_user"] == pytest.approx(20)
    assert k["revenue_per_purchasing_customer"] == pytest.approx(80)       # only A bought
    assert k["repeat_purchase_revenue"] == 50 and k["repeat_orders"] == 1


def test_category_revenue(cleaned):
    cat = rv.category_revenue(cleaned.order_items).set_index("item_category")
    assert cat.loc["Bags", "revenue"] == 60       # P2 $10 (T1) + P4 $50 (T2)
    assert cat.loc["Apparel", "revenue"] == 20    # P1: 2 x $10
    assert cat["revenue_share"].sum() == pytest.approx(1.0)
    assert cat["cumulative_share"].iloc[-1] == pytest.approx(1.0)


def test_top_products(cleaned):
    t = rv.top_products(cleaned.order_items, 1)
    assert t.iloc[0]["item_id"] == "P4" and t.iloc[0]["revenue"] == 50


def test_revenue_trend_fills_empty_days(cleaned):
    t = rv.revenue_trend(cleaned.orders, "D")
    assert len(t) == 8                              # 01-01 .. 01-08 inclusive
    assert t.set_index("period").loc[pd.Timestamp("2021-01-04"), "revenue"] == 0
    assert t["revenue"].sum() == 80


def test_session_channel_performance(cleaned):
    p = ma.session_channel_performance(cleaned.sessions, cleaned.orders).set_index("channel")
    assert p.loc["Organic Search", "sessions"] == 3 and p.loc["Organic Search", "purchases"] == 2
    assert p.loc["Organic Search", "revenue"] == 80
    assert p.loc["Organic Search", "conversion_rate"] == pytest.approx(2 / 3)
    assert p.loc["Direct", "revenue"] == 0 and p.loc["Direct", "conversion_rate"] == 0


def test_acquisition_channel_arpu(cleaned):
    a = ma.acquisition_channel_performance(cleaned.users, cleaned.orders).set_index("acquisition_channel")
    assert a.loc["Organic Search", "arpu"] == pytest.approx(80)
    assert a.loc["Organic Search", "repeat_purchasers"] == 1
    assert a.loc["Direct", "arpu"] == 0
    assert a["share_of_revenue"].sum() == pytest.approx(1.0)


def test_cac_roas_only_with_spend(cleaned):
    acq = ma.acquisition_channel_performance(cleaned.users, cleaned.orders)
    assert ma.cac_roas(acq, None) is None
    assert ma.cac_roas(acq, pd.DataFrame()) is None
    out = ma.cac_roas(acq, pd.DataFrame({"channel": ["Organic Search"], "spend": [40.0]})).iloc[0]
    assert out["cac"] == pytest.approx(40.0) and out["roas"] == pytest.approx(2.0)


def test_empty_inputs_do_not_crash(cleaned):
    empty = cleaned.sessions.iloc[0:0]
    assert ua.active_users_by_period(empty).empty
    assert math.isnan(ua.engagement_summary(empty)["sessions_per_user"])
    assert math.isnan(ua.dau_mau_ratio(empty)["ratio"])
    k = rv.revenue_kpis(cleaned.orders.iloc[0:0], 0)
    assert k["total_revenue"] == 0 and math.isnan(k["aov"]) and math.isnan(k["revenue_per_user"])
    assert rv.category_revenue(cleaned.order_items.iloc[0:0]).empty
    assert ma.session_channel_performance(empty, cleaned.orders.iloc[0:0]).empty


def test_filters(cleaned):
    s = cleaned.sessions
    assert len(apply_filters(s, devices=["mobile"])) == 2
    assert len(apply_filters(s, channels=["Email"])) == 1
    assert len(apply_filters(s, start="2021-01-02", end="2021-01-03")) == 3
    assert apply_filters(s, devices=[]).empty


def test_safe_div_and_wilson():
    assert math.isnan(safe_div(1, 0)) and safe_div(1, 4) == 0.25
    lo, hi = wilson_interval(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    assert all(math.isnan(v) for v in wilson_interval(0, 0))
    assert wilson_interval(0, 50)[0] == pytest.approx(0, abs=1e-12)
