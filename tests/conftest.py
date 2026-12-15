"""Shared fixtures: a tiny hand-built raw event table whose correct answers are known by hand."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingestion.clean_data import clean_events  # noqa: E402


def _ts(date: str, hms: str = "10:00:00") -> str:
    """Microsecond UTC epoch string, as in GA4 exports."""
    return str(int(pd.Timestamp(f"{date} {hms}", tz="UTC").timestamp() * 1_000_000))


def _row(date, hms, name, user, sess, device="desktop", country="US", source="google", medium="organic",
         tid=None, rev=None, item=None, cat=None, price=None, qty=None):
    return {
        "event_date": date.replace("-", ""), "event_timestamp": _ts(date, hms), "event_name": name,
        "user_pseudo_id": user, "ga_session_id": sess, "device_category": device, "country": country,
        "source": source, "medium": medium, "transaction_id": tid, "purchase_revenue": rev,
        "item_id": item, "item_name": item, "item_category": cat, "price": price, "quantity": qty,
    }


@pytest.fixture
def raw_events() -> pd.DataFrame:
    """
    Hand-built scenario (UTC days 2021-01-01 .. 2021-01-08)

    userA  desktop, google/organic
      s1 (01-01): session_start, view_item, add_to_cart, begin_checkout, purchase T1 ($30 = 2 x $10 + 1 x $10)
      s2 (01-02): session_start, view_item                     -> active on day 1 after first visit
      s3 (01-08): session_start, view_item, add_to_cart, begin_checkout, purchase T2 ($50)
    userB  mobile, (direct)/(none)
      s4 (01-01): session_start, view_item, add_to_cart        -> abandons cart
    userC  mobile, newsletter/email
      s5 (01-02): session_start, view_item
    userD  desktop, google/cpc
      s6 (01-03): session_start only
    """
    r = []
    # userA s1  - purchase T1 has TWO item rows (event x item) and the purchase event is re-fired once
    r += [_row("2021-01-01", "10:00:00", "session_start", "A", "1")]
    r += [_row("2021-01-01", "10:00:10", "view_item", "A", "1", item="P1", cat="Apparel", price=10, qty=1)]
    r += [_row("2021-01-01", "10:00:20", "add_to_cart", "A", "1", item="P1", cat="Apparel", price=10, qty=2)]
    r += [_row("2021-01-01", "10:00:30", "begin_checkout", "A", "1", item="P1", cat="Apparel", price=10, qty=2)]
    r += [_row("2021-01-01", "10:00:30", "begin_checkout", "A", "1", item="P2", cat="Bags", price=10, qty=1)]
    for _ in range(2):   # original + re-fire (different timestamp second for the re-fire)
        pass
    r += [_row("2021-01-01", "10:01:00", "purchase", "A", "1", tid="T1", rev=30, item="P1", cat="Apparel", price=10, qty=2)]
    r += [_row("2021-01-01", "10:01:00", "purchase", "A", "1", tid="T1", rev=30, item="P2", cat="Bags", price=10, qty=1)]
    r += [_row("2021-01-01", "10:01:05", "purchase", "A", "1", tid="T1", rev=30, item="P1", cat="Apparel", price=10, qty=2)]  # re-fire
    r += [_row("2021-01-01", "10:01:05", "purchase", "A", "1", tid="T1", rev=30, item="P2", cat="Bags", price=10, qty=1)]
    # userA s2, s3
    r += [_row("2021-01-02", "09:00:00", "session_start", "A", "2")]
    r += [_row("2021-01-02", "09:00:10", "view_item", "A", "2", item="P3", cat="Office", price=5, qty=1)]
    r += [_row("2021-01-08", "09:00:00", "session_start", "A", "3")]
    r += [_row("2021-01-08", "09:00:10", "view_item", "A", "3", item="P4", cat="Bags", price=50, qty=1)]
    r += [_row("2021-01-08", "09:00:20", "add_to_cart", "A", "3", item="P4", cat="Bags", price=50, qty=1)]
    r += [_row("2021-01-08", "09:00:30", "begin_checkout", "A", "3", item="P4", cat="Bags", price=50, qty=1)]
    r += [_row("2021-01-08", "09:01:00", "purchase", "A", "3", tid="T2", rev=50, item="P4", cat="Bags", price=50, qty=1)]
    # userB
    r += [_row("2021-01-01", "12:00:00", "session_start", "B", "4", device="mobile", source="(direct)", medium="(none)")]
    r += [_row("2021-01-01", "12:00:10", "view_item", "B", "4", device="mobile", source="(direct)", medium="(none)",
               item="P1", cat="Apparel", price=10, qty=1)]
    r += [_row("2021-01-01", "12:00:20", "add_to_cart", "B", "4", device="mobile", source="(direct)", medium="(none)",
               item="P1", cat="Apparel", price=10, qty=1)]
    # userC
    r += [_row("2021-01-02", "15:00:00", "session_start", "C", "5", device="mobile", source="newsletter", medium="email")]
    r += [_row("2021-01-02", "15:00:10", "view_item", "C", "5", device="mobile", source="newsletter", medium="email",
               item="P2", cat="Bags", price=10, qty=1)]
    # userD
    r += [_row("2021-01-03", "08:00:00", "session_start", "D", "6", source="google", medium="cpc")]
    return pd.DataFrame(r).astype("string").astype(object)


@pytest.fixture
def cleaned(raw_events):
    return clean_events(raw_events)
