"""Retention: exact day-N, eligibility, cohorts, repeat purchase, churn."""
import math

import pandas as pd
import pytest

from analytics import retention_analysis as ra


@pytest.fixture
def act(cleaned):
    return ra.build_activity(cleaned.sessions)


def test_activity_pairs_are_distinct(act):
    assert len(act) == 6    # A: 01-01, 01-02, 01-08 | B 01-01 | C 01-02 | D 01-03


def test_day_1_retention(cleaned, act):
    r = ra.day_n_retention(act, cleaned.users, 1, "2021-01-08")
    # eligible: first_seen + 1 <= 01-08 -> all 4. Retained on exactly day+1: A (01-02). B no, C no, D no.
    assert (r["eligible"], r["retained"]) == (4, 1)
    assert r["rate"] == pytest.approx(0.25)


def test_day_7_retention_eligibility_and_exactness(cleaned, act):
    r = ra.day_n_retention(act, cleaned.users, 7, "2021-01-08")
    # eligible: first_seen <= 01-01 -> A, B. Retained exactly 01-08: A only.
    assert (r["eligible"], r["retained"]) == (2, 1)
    assert r["rate"] == pytest.approx(0.5)


def test_young_users_are_excluded_not_counted_as_lost(cleaned, act):
    r = ra.day_n_retention(act, cleaned.users, 30, "2021-01-08")
    assert r["eligible"] == 0 and math.isnan(r["rate"])


def test_day_n_is_exact_day_not_within_window(cleaned, act):
    # A is active on days 0, 1, 7 -> day 2..6 must be 0 even though A "came back within a week".
    assert ra.day_n_retention(act, cleaned.users, 3, "2021-01-08")["retained"] == 0


def test_retention_curve(cleaned, act):
    c = ra.retention_curve(act, cleaned.users, 7, "2021-01-08").set_index("day")
    assert c.loc[0, "rate"] == pytest.approx(1.0)
    assert c.loc[1, "retained"] == 1 and c.loc[7, "retained"] == 1


def test_weekly_cohort_matrix(cleaned, act):
    res = ra.cohort_retention_matrix(act, cleaned.users, "W", "2021-01-08")
    m = res.matrix
    cohort = pd.Timestamp("2020-12-28")           # all 4 users first seen 01-01..01-03
    assert res.sizes[cohort] == 4
    assert m.loc[cohort, 0] == pytest.approx(1.0)
    assert m.loc[cohort, 1] == pytest.approx(0.25)   # only A active in the week of 01-04 (01-08)


def test_monthly_cohort_matrix(cleaned, act):
    m = ra.cohort_retention_matrix(act, cleaned.users, "M", "2021-01-08").matrix
    assert m.shape == (1, 1) and m.iloc[0, 0] == 1.0


def test_unobservable_periods_are_nan():
    users = pd.DataFrame({"user_id": ["a", "b"], "first_seen_date": ["2021-01-01", "2021-01-11"]})
    act = pd.DataFrame({"user_id": ["a", "b"], "date": pd.to_datetime(["2021-01-01", "2021-01-11"])})
    m = ra.cohort_retention_matrix(act, users, "W", "2021-01-12").matrix
    assert m.loc[pd.Timestamp("2021-01-11")].isna().iloc[1:].all()     # newest cohort: no later week observable yet
    assert m.loc[pd.Timestamp("2020-12-28"), 1] == 0.0                # old cohort: observable and 0


def test_retention_trend(cleaned, act):
    t = ra.retention_trend(act, cleaned.users, 1, "W", "2021-01-08")
    assert t["eligible"].tolist() == [4] and t["retained"].tolist() == [1]


def test_repeat_purchase_and_returning(cleaned):
    rp = ra.repeat_purchase_rate(cleaned.orders)
    assert (rp["customers"], rp["repeat_customers"]) == (1, 1) and rp["rate"] == 1.0
    assert ra.returning_customer_pct(cleaned.orders)["pct"] == 1.0
    freq = ra.purchase_frequency_distribution(cleaned.orders)
    assert freq["orders"].tolist() == [2] and freq["customers"].tolist() == [1]


def test_days_between_orders(cleaned):
    g = ra.days_between_orders(cleaned.orders)
    # 01-01 10:01:00 -> 01-08 09:01:00 = 6 days 23 hours = 167 / 24 days
    assert len(g) == 1 and g.iloc[0] == pytest.approx(167 / 24)


def test_returning_customer_pct_uses_full_history():
    """In a narrow window, a buyer whose 2nd-ever order falls in the window is 'returning'."""
    o = pd.DataFrame({"user_id": ["a", "b"], "transaction_id": ["t1", "t2"], "order_number": [2, 1]})
    r = ra.returning_customer_pct(o)
    assert r["returning_customers"] == 1 and r["pct"] == 0.5


def test_user_churn_window(cleaned):
    # as_of 2021-02-15, window 30 -> cutoff 01-16. Everyone first seen <= cutoff; last_seen <= cutoff for all.
    c = ra.churn_summary(cleaned.users, "2021-02-15", 30)
    assert (c["eligible"], c["churned"]) == (4, 4) and c["churn_rate"] == 1.0
    # as_of 01-20 -> cutoff 12-21: nobody is old enough to be judged
    c2 = ra.churn_summary(cleaned.users, "2021-01-20", 30)
    assert c2["eligible"] == 0 and math.isnan(c2["churn_rate"])
    # as_of 01-10, window 5 -> cutoff 01-05: eligible all; A last seen 01-08 is active; B, C, D churned
    c3 = ra.churn_summary(cleaned.users, "2021-01-10", 5)
    assert (c3["eligible"], c3["churned"], c3["active"]) == (4, 3, 1)


def test_customer_churn_and_by_dimension(cleaned):
    assert ra.customer_churn(cleaned.orders, "2021-03-01", 30)["lapse_rate"] == 1.0
    by = ra.churn_by_dimension(cleaned.users, "2021-01-10", "acquisition_channel", 5).set_index("acquisition_channel")
    assert by.loc["Organic Search", "churn_rate"] == 0.0 and by.loc["Direct", "churn_rate"] == 1.0


def test_empty_retention(cleaned):
    eu, ea = cleaned.users.iloc[0:0], ra.build_activity(cleaned.sessions.iloc[0:0])
    assert math.isnan(ra.day_n_retention(ea, eu, 1)["rate"])
    assert ra.cohort_retention_matrix(ea, eu, "W").matrix.empty
    assert math.isnan(ra.repeat_purchase_rate(cleaned.orders.iloc[0:0])["rate"])
    assert ra.days_between_orders(cleaned.orders.iloc[0:0]).empty
    assert math.isnan(ra.churn_summary(eu, "2021-01-10")["churn_rate"])
