"""Generate a SYNTHETIC demo dataset in the flattened GA4 export schema.

*** THIS IS NOT REAL DATA. ***
It exists only so the pipeline, SQL and dashboard can be run end-to-end when the real
Google Analytics 4 BigQuery sample cannot be downloaded. Every number it produces
(conversion rates, channel quality, retention...) is an artefact of the parameters
below, not a real-world finding. A sidecar ``.meta.json`` marks the file synthetic and
the dashboard shows a banner whenever synthetic data is loaded.

The generator deliberately injects realistic data-quality problems (re-fired purchase
events, purchases with no transaction_id, exact duplicate rows, missing device,
unparseable timestamps) so the cleaning pipeline has real work to do.

Usage:  python -m ingestion.generate_demo_data [--users 20000] [--seed 42]
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import config

CATEGORIES = {  # name -> (n_products, median price)
    "Apparel": (14, 28.0),
    "Accessories": (10, 12.0),
    "Bags": (8, 36.0),
    "Drinkware": (10, 14.0),
    "Office": (10, 9.0),
    "Lifestyle": (8, 22.0),
}
CHANNELS = {  # channel -> (share of new users, conversion multiplier, revisit multiplier, (source, medium) options)
    "Organic Search": (0.32, 1.00, 1.0, [("google", "organic"), ("bing", "organic"), ("yahoo", "organic")]),
    "Direct":         (0.20, 1.25, 1.2, [("(direct)", "(none)")]),
    "Paid Search":    (0.16, 0.90, 0.9, [("google", "cpc"), ("bing", "cpc")]),
    "Email":          (0.08, 1.60, 1.6, [("newsletter", "email")]),
    "Organic Social": (0.09, 0.55, 0.8, [("facebook.com", "social"), ("instagram", "social")]),
    "Referral":       (0.07, 1.00, 0.9, [("partner-site.example", "referral")]),
    "Display":        (0.05, 0.45, 0.6, [("display-network", "display")]),
    "Affiliates":     (0.03, 1.10, 0.9, [("affiliate-network", "affiliate")]),
}
DEVICES = {"desktop": (0.42, 1.35, 1.00), "mobile": (0.53, 0.75, 0.78), "tablet": (0.05, 1.00, 0.95)}
# device -> (share, overall conversion multiplier, begin_checkout-given-cart multiplier)
COUNTRIES = {"United States": 0.44, "India": 0.12, "Canada": 0.07, "United Kingdom": 0.06,
             "Germany": 0.04, "France": 0.03, "Japan": 0.03, "Australia": 0.03, "Brazil": 0.03,
             "Spain": 0.02, "Netherlands": 0.02, "Singapore": 0.02, "Mexico": 0.02, "Italy": 0.02,
             "Other": 0.05}


def _catalog(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    n = 1
    for cat, (count, med) in CATEGORIES.items():
        for i in range(1, count + 1):
            price = round(float(np.exp(rng.normal(np.log(med), 0.35))), 2)
            rows.append((f"SYN{n:04d}", f"{cat} item {i:02d}", cat, price))
            n += 1
    cat_df = pd.DataFrame(rows, columns=["item_id", "item_name", "item_category", "price"])
    pop = rng.zipf(1.6, len(cat_df)).astype(float)  # a few products get most of the views
    cat_df["popularity"] = pop / pop.sum()
    return cat_df


def generate(n_users: int = 20000, start: str = "2020-11-01", end: str = "2021-01-31",
             seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start_d = datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
    end_d = datetime.fromisoformat(end).replace(tzinfo=timezone.utc)
    n_days = (end_d - start_d).days + 1
    catalog = _catalog(rng)
    n_items = len(catalog)

    # Day-of-window weights: weekend dip, a late-November promo bump, a pre-holiday peak.
    days = [start_d + timedelta(days=i) for i in range(n_days)]
    w = np.array([0.85 if d.weekday() >= 5 else 1.0 for d in days])
    for i, d in enumerate(days):
        if d.month == 11 and d.day in (27, 28, 29, 30):
            w[i] *= 1.8
        if d.month == 12 and 8 <= d.day <= 17:
            w[i] *= 1.3
        if d.month == 12 and d.day >= 24:
            w[i] *= 0.7
    w = w / w.sum()

    ch_names = list(CHANNELS)
    ch_p = np.array([CHANNELS[c][0] for c in ch_names])
    ch_p /= ch_p.sum()
    dev_names = list(DEVICES)
    dev_p = np.array([DEVICES[d][0] for d in dev_names])
    ctry_names = list(COUNTRIES)
    ctry_p = np.array(list(COUNTRIES.values()))
    ctry_p /= ctry_p.sum()
    hour_w = np.array([1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 8, 8, 8, 8, 8, 8, 9, 10, 10, 9, 7, 4, 2], float)
    hour_w /= hour_w.sum()

    rows: list[dict] = []
    txn_counter = 0

    def emit(ts_us, name, uid, sid, dev, ctry, src, med, items=None, tid=None, revenue=None):
        base = {"event_date": datetime.fromtimestamp(ts_us / 1e6, tz=timezone.utc).strftime("%Y%m%d"),
                "event_timestamp": int(ts_us), "event_name": name, "user_pseudo_id": uid,
                "ga_session_id": sid, "device_category": dev, "country": ctry, "source": src,
                "medium": med, "transaction_id": tid, "purchase_revenue": revenue}
        if not items:
            rows.append({**base, "item_id": None, "item_name": None, "item_category": None,
                         "price": None, "quantity": None})
        else:
            for it in items:
                rows.append({**base, **it})

    def item_dict(idx, qty=1):
        r = catalog.iloc[idx]
        return {"item_id": r.item_id, "item_name": r.item_name, "item_category": r.item_category,
                "price": r.price, "quantity": qty}

    for u in range(n_users):
        uid = f"{rng.integers(10**8, 10**9)}.{rng.integers(10**8, 10**9)}"
        ch = ch_names[rng.choice(len(ch_names), p=ch_p)]
        ch_share, ch_conv, ch_revisit, ch_opts = CHANNELS[ch]
        dev = dev_names[rng.choice(len(dev_names), p=dev_p)]
        _, dev_conv, dev_checkout = DEVICES[dev]
        ctry = ctry_names[rng.choice(len(ctry_names), p=ctry_p)]
        propensity = float(np.exp(rng.normal(0, 0.45)))

        first_day = int(rng.choice(n_days, p=w))
        p_more = min(0.75, 0.45 * ch_revisit)
        n_sessions = 1 + int(min(12, rng.geometric(1 - p_more) - 1))
        day = first_day
        for s_idx in range(n_sessions):
            if s_idx > 0:
                day += int(rng.choice([0, 1, 2, 3, 5, 8, 13, 21], p=[.08, .2, .17, .14, .14, .12, .09, .06]))
            if day >= n_days:
                break
            src, med = ch_opts[rng.integers(len(ch_opts))]
            if s_idx > 0 and rng.random() < 0.45:   # returning sessions often arrive via direct
                src, med = "(direct)", "(none)"
            hour = int(rng.choice(24, p=hour_w))
            t0 = days[day] + timedelta(hours=hour, minutes=int(rng.integers(60)), seconds=int(rng.integers(60)))
            ts = t0.timestamp() * 1e6
            sid = str(int(t0.timestamp()))
            s_dev, s_ctry = dev, ctry

            boost = 1.5 if s_idx > 0 else 1.0
            q = propensity * ch_conv * dev_conv * boost
            p_view = min(0.95, 0.60 * (0.9 + 0.1 * q))
            p_cart = min(0.9, 0.13 * q)
            p_checkout = min(0.95, 0.58 * dev_checkout * (0.9 + 0.1 * q))
            p_buy = min(0.95, 0.50 * (0.9 + 0.1 * q))

            def step(sec_lo=4, sec_hi=70):
                nonlocal ts
                ts += int(rng.integers(sec_lo, sec_hi)) * 1e6
                return ts

            emit(ts, "session_start", uid, sid, s_dev, s_ctry, src, med)
            emit(step(1, 3), "page_view", uid, sid, s_dev, s_ctry, src, med)
            for _ in range(int(rng.poisson(1.6))):
                emit(step(), "page_view", uid, sid, s_dev, s_ctry, src, med)
            if rng.random() < 0.5:
                emit(step(), "scroll", uid, sid, s_dev, s_ctry, src, med)

            viewed: list[int] = []
            if rng.random() < p_view:
                k = 1 + int(rng.poisson(1.4))
                viewed = list(rng.choice(n_items, size=min(k, n_items), replace=False, p=catalog.popularity))
                for idx in viewed:
                    emit(step(), "view_item", uid, sid, s_dev, s_ctry, src, med, items=[item_dict(idx)])
            if viewed and rng.random() < p_cart:
                n_cart = min(len(viewed), 1 + int(rng.random() < 0.35) + int(rng.random() < 0.1))
                cart = viewed[:n_cart]
                qtys = [1 + int(rng.random() < 0.15) for _ in cart]
                for idx, qty in zip(cart, qtys):
                    emit(step(), "add_to_cart", uid, sid, s_dev, s_ctry, src, med, items=[item_dict(idx, qty)])
                if rng.random() < p_checkout:
                    items = [item_dict(i, qy) for i, qy in zip(cart, qtys)]
                    emit(step(), "begin_checkout", uid, sid, s_dev, s_ctry, src, med, items=items)
                    if rng.random() < p_buy:
                        txn_counter += 1
                        tid = f"SYN-T{txn_counter:07d}"
                        revenue = round(sum(i["price"] * i["quantity"] for i in items), 2)
                        t_buy = step(20, 240)
                        # Data-quality noise ------------------------------------------------
                        if rng.random() < 0.012:
                            tid_used = "(not set)"
                        else:
                            tid_used = tid
                        emit(t_buy, "purchase", uid, sid, s_dev, s_ctry, src, med,
                             items=items, tid=tid_used, revenue=revenue)
                        if rng.random() < 0.025 and tid_used == tid:   # re-fired purchase event
                            emit(t_buy + int(rng.integers(2, 30)) * 1e6, "purchase", uid, sid, s_dev, s_ctry,
                                 src, med, items=items, tid=tid, revenue=revenue)

    df = pd.DataFrame(rows)
    # More noise: exact duplicate rows, missing device, unparseable timestamps.
    dup = df.sample(frac=0.004, random_state=seed)
    df = pd.concat([df, dup], ignore_index=True)
    sess_key = df["user_pseudo_id"] + "." + df["ga_session_id"]
    miss_sessions = set(pd.Series(sess_key.unique()).sample(frac=0.003, random_state=seed))
    df.loc[sess_key.isin(miss_sessions), "device_category"] = "(not set)"
    bad = df.sample(n=12, random_state=seed).index
    df.loc[bad, "event_timestamp"] = None
    df = df.sample(frac=1.0, random_state=seed).reset_index(drop=True)   # shuffle: order must not matter
    return df


def main(argv: list[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--users", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=config.SYNTHETIC_SAMPLE_PATH)
    args = ap.parse_args(argv)
    df = generate(n_users=args.users, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False, compression="gzip")
    meta = {
        "is_synthetic": True,
        "description": "SYNTHETIC demo data generated by ingestion/generate_demo_data.py. "
                       "Not real. Findings derived from it are illustrative only.",
        "generator_seed": args.seed,
        "n_users_requested": args.users,
        "rows": int(len(df)),
    }
    Path(str(args.out) + ".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Wrote {len(df):,} rows to {args.out} (SYNTHETIC)")
    return args.out


if __name__ == "__main__":
    main()
