"""Cleaning pipeline: duplicates, missing values, timestamps, order de-duplication, empty input."""
import pandas as pd
import pytest

from ingestion.clean_data import clean_events, map_channel
from ingestion.load_data import SchemaError, validate_schema


def test_orders_are_unique_transactions_not_purchase_rows(cleaned):
    # Raw has 6 purchase rows (T1: 2 items x 2 fires, + T2) but only 2 real orders.
    assert sorted(cleaned.orders["transaction_id"]) == ["T1", "T2"]
    assert cleaned.quality["duplicate_purchase_events_removed"] == 1


def test_revenue_counted_once_per_order(cleaned):
    rev = cleaned.orders.set_index("transaction_id")["revenue"]
    assert rev["T1"] == 30 and rev["T2"] == 50
    assert cleaned.orders["revenue"].sum() == 80          # not 30*4 + 50
    assert cleaned.order_items["item_revenue"].sum() == 80  # items reconcile to orders


def test_order_numbering_and_repeat_flag(cleaned):
    o = cleaned.orders.set_index("transaction_id")
    assert o.loc["T1", "order_number"] == 1 and o.loc["T1", "is_repeat_order"] == 0
    assert o.loc["T2", "order_number"] == 2 and o.loc["T2", "is_repeat_order"] == 1


def test_sessions_and_users_counts(cleaned):
    assert len(cleaned.sessions) == 6
    assert len(cleaned.users) == 4
    first = cleaned.users.set_index("user_id")
    assert first.loc["A", "n_sessions"] == 3
    assert first.loc["A", "first_seen_date"] == "2021-01-01"
    assert first.loc["A", "last_seen_date"] == "2021-01-08"


def test_acquisition_channel_is_first_touch(cleaned):
    u = cleaned.users.set_index("user_id")["acquisition_channel"]
    assert u["A"] == "Organic Search" and u["B"] == "Direct" and u["C"] == "Email" and u["D"] == "Paid Search"


def test_imputed_timestamp_on_one_purchase_row_does_not_lose_order_items(raw_events):
    """Regression: a purchase item row with a missing timestamp (imputed to midnight) used to become the
    order's 'earliest' event and caused the genuine item rows to be discarded as re-fires."""
    raw = raw_events.copy()
    victim = raw.index[(raw["event_name"] == "purchase") & (raw["transaction_id"] == "T1") & (raw["item_id"] == "P2")][0]
    raw.loc[victim, "event_timestamp"] = None
    res = clean_events(raw)
    assert res.quality["timestamps_imputed_from_event_date"] == 1
    assert res.orders.set_index("transaction_id").loc["T1", "revenue"] == 30
    assert res.order_items[res.order_items["transaction_id"] == "T1"]["item_revenue"].sum() == 30
    assert res.orders.set_index("transaction_id").loc["T1", "order_ts"] == "2021-01-01 10:01:00"   # real time kept
    assert len(res.orders) == 2


def test_exact_duplicate_rows_removed(raw_events):
    doubled = pd.concat([raw_events, raw_events.iloc[:5]], ignore_index=True)
    res = clean_events(doubled)
    assert res.quality["rows_dropped_exact_duplicates"] == 5
    assert len(res.events) == len(clean_events(raw_events).events)


def test_purchase_without_transaction_id_is_quarantined(raw_events):
    extra = raw_events.iloc[[0]].copy()
    extra["event_name"] = "purchase"
    extra["event_timestamp"] = str(int(extra["event_timestamp"].iloc[0]) + 5_000_000)
    extra["transaction_id"] = "(not set)"
    extra["purchase_revenue"] = "99"
    res = clean_events(pd.concat([raw_events, extra], ignore_index=True))
    assert res.quality["purchase_events_quarantined_no_transaction_id"] == 1
    assert len(res.orders) == 2 and res.orders["revenue"].sum() == 80


def test_missing_timestamp_falls_back_to_event_date(raw_events):
    raw = raw_events.copy()
    raw.loc[0, "event_timestamp"] = None
    res = clean_events(raw)
    assert res.quality["timestamps_imputed_from_event_date"] == 1
    assert res.quality["rows_dropped_unparseable_timestamp"] == 0


def test_rows_missing_identifiers_are_dropped(raw_events):
    raw = raw_events.copy()
    raw.loc[0, "user_pseudo_id"] = None
    res = clean_events(raw)
    assert res.quality["rows_dropped_missing_identifier"] == 1


def test_negative_values_nulled(raw_events):
    raw = raw_events.copy()
    raw.loc[raw["item_id"].notna().idxmax(), "price"] = "-5"
    assert clean_events(raw).quality["invalid_negative_values_nulled"] == 1


def test_missing_device_becomes_unknown(raw_events):
    raw = raw_events.copy()
    raw.loc[raw["user_pseudo_id"] == "D", "device_category"] = "(not set)"
    assert clean_events(raw).sessions.set_index("session_id").loc["D.6", "device_category"] == "unknown"


def test_empty_input_returns_empty_tables(raw_events):
    res = clean_events(raw_events.iloc[0:0])
    assert res.sessions.empty and res.orders.empty and res.users.empty and res.events.empty


def test_schema_validation_requires_core_columns():
    with pytest.raises(SchemaError):
        validate_schema(pd.DataFrame({"event_name": ["x"]}))


@pytest.mark.parametrize("source,medium,expected", [
    ("google", "organic", "Organic Search"), ("google", "cpc", "Paid Search"), ("(direct)", "(none)", "Direct"),
    ("newsletter", "email", "Email"), ("facebook.com", "social", "Organic Social"), ("facebook", "cpc", "Paid Social"),
    ("partner.com", "referral", "Referral"), (None, None, "Unassigned"), ("x", "display", "Display"),
])
def test_channel_mapping(source, medium, expected):
    assert map_channel(source, medium) == expected
