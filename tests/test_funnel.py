"""Funnel: cumulative definition, step conversion, drop-off, segments, edge cases."""
import math

import pandas as pd
import pytest

from analytics import funnel_analysis as fa


def test_session_funnel_counts(cleaned):
    t = fa.funnel_table(cleaned.sessions).set_index("stage")
    # 6 sessions; product view in s1,s2,s3,s4,s5; cart in s1,s3,s4; checkout in s1,s3; purchase in s1,s3
    assert t["count"].tolist() == [6, 5, 3, 2, 2]


def test_step_conversion_and_dropoff(cleaned):
    t = fa.funnel_table(cleaned.sessions).set_index("stage")
    assert math.isnan(t.loc["session_start", "step_conversion"])
    assert t.loc["view_item", "step_conversion"] == pytest.approx(5 / 6)
    assert t.loc["add_to_cart", "step_conversion"] == pytest.approx(3 / 5)
    assert t.loc["begin_checkout", "step_conversion"] == pytest.approx(2 / 3)
    assert t.loc["purchase", "step_conversion"] == pytest.approx(1.0)
    assert t.loc["add_to_cart", "step_dropoff"] == pytest.approx(2 / 5)
    assert (t["step_conversion"].dropna() + t["step_dropoff"].dropna()).tolist() == pytest.approx([1.0] * 4)


def test_overall_conversion(cleaned):
    assert fa.overall_conversion(cleaned.sessions) == pytest.approx(2 / 6)


def test_user_level_funnel(cleaned):
    t = fa.funnel_table(cleaned.sessions, "user").set_index("stage")
    # users: A (all stages), B (cart), C (view), D (none)
    assert t["count"].tolist() == [4, 3, 2, 1, 1]


def test_biggest_dropoff(cleaned):
    bd = fa.biggest_dropoff(fa.funnel_table(cleaned.sessions))
    assert (bd["from_stage"], bd["to_stage"]) == ("Product view", "Add to cart")
    assert bd["dropoff_rate"] == pytest.approx(0.4) and bd["lost"] == 2


def test_funnel_is_cumulative_even_with_missing_events():
    """A purchase logged without a begin_checkout must not make the funnel increase."""
    s = pd.DataFrame({"user_id": ["u"], "has_session_start": [1], "has_view_item": [1], "has_add_to_cart": [1],
                      "has_begin_checkout": [0], "has_purchase": [1]})
    t = fa.funnel_table(s)
    assert t["count"].tolist() == [1, 1, 1, 0, 0]
    assert (t["step_conversion"].dropna() <= 1).all()


def test_device_and_channel_breakdown(cleaned):
    d = fa.conversion_by_dimension(cleaned.sessions, "device_category").set_index("device_category")
    assert d.loc["desktop", "sessions"] == 4 and d.loc["desktop", "purchasing_sessions"] == 2
    assert d.loc["desktop", "conversion_rate"] == pytest.approx(0.5)
    assert d.loc["mobile", "conversion_rate"] == 0
    assert (d["ci_low"] <= d["conversion_rate"]).all() and (d["conversion_rate"] <= d["ci_high"]).all()
    long = fa.funnel_by_dimension(cleaned.sessions, "channel")
    assert set(long["channel"]) == {"Organic Search", "Direct", "Email", "Paid Search"}


def test_conversion_trend(cleaned):
    t = fa.conversion_trend(cleaned.sessions, "D").set_index("period")
    assert t.loc[pd.Timestamp("2021-01-01"), "conversion_rate"] == pytest.approx(0.5)   # s1 buys, s4 does not
    assert t.loc[pd.Timestamp("2021-01-08"), "conversion_rate"] == pytest.approx(1.0)


def test_empty_funnel(cleaned):
    empty = cleaned.sessions.iloc[0:0]
    t = fa.funnel_table(empty)
    assert t["count"].tolist() == [0] * 5
    assert math.isnan(t.loc[1, "step_conversion"])
    assert fa.biggest_dropoff(t) is None
    assert fa.funnel_by_dimension(empty, "channel").empty
    assert fa.conversion_by_dimension(empty, "channel").empty
