"""Turn computed metrics into product recommendations.

Every recommendation is *generated from the data in scope* - nothing is hard-coded about
what the numbers "should" show. Each record separates:

* ``evidence``        - MEASURED values computed from the data;
* ``root_cause``      - a HYPOTHESIS (the data cannot prove why a drop-off happens);
* ``expected_impact`` - an ESTIMATED scenario with its assumptions stated, or "not estimated".

Impact scenarios are deliberately simple and transparent (e.g. "+10% relative improvement in
one funnel step, everything downstream and AOV unchanged"). They are sensitivity
illustrations, not forecasts.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config
from analytics import ab_testing, funnel_analysis, marketing_analysis, retention_analysis, revenue_analysis
from analytics.common import safe_div

SCENARIO_LIFT = 0.10          # relative improvement used in "what if" scenarios
MIN_SESSIONS_FOR_SEGMENT = 500


def _pct(x: float, d: int = 1) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x * 100:.{d}f}%"


def _money(x: float) -> str:
    return "n/a" if x is None or pd.isna(x) else f"${x:,.0f}"


_STEP_PLAYBOOK = {
    "Product view": (
        "Many sessions end before a single product page is seen.",
        "Landing pages that do not match the intent of the traffic source, slow first load, or weak navigation / search.",
        "Improve landing-page relevance per channel, speed up first load, and surface search and best-sellers above the fold.",
        "Product-view rate per session; bounce-like (single-event) session rate",
    ),
    "Add to cart": (
        "Shoppers view products but rarely add them to the cart.",
        "Missing decision information on product pages (price vs. value, delivery cost and time, size / fit, reviews) or weak calls to action.",
        "Show delivery cost and date on the product page, add social proof, make the add-to-cart button persistent on mobile.",
        "View-to-cart rate; add-to-cart events per product view",
    ),
    "Begin checkout": (
        "Many carts are abandoned before checkout starts.",
        "Cart-stage friction: surprise shipping or tax, forced registration, unclear totals, no reason to act now.",
        "Show total cost early, offer guest checkout, add a cart-reminder email / on-site save-for-later.",
        "Cart-to-checkout rate; cart abandonment rate",
    ),
    "Purchase": (
        "Shoppers start checkout but do not complete the purchase.",
        "Checkout friction: long forms, limited payment methods, validation errors, trust concerns or performance issues.",
        "Simplify the checkout (fewer fields, express payment / wallets, inline validation) and validate it with an A/B test.",
        "Checkout completion rate; checkout error rate",
    ),
}


def _rec(**kw) -> dict:
    kw.setdefault("priority", "Medium")
    kw.setdefault("impact_value", 0.0)
    return kw


def generate_recommendations(sessions: pd.DataFrame, orders: pd.DataFrame, order_items: pd.DataFrame,
                             users: pd.DataFrame, as_of, quality: dict | None = None) -> list[dict]:
    """Build the recommendation list for the data in scope (already filtered by the caller)."""
    recs: list[dict] = []
    if sessions.empty:
        return recs
    kpis = revenue_analysis.revenue_kpis(orders, sessions["user_id"].nunique())
    aov, total_rev, n_orders = kpis["aov"], kpis["total_revenue"], kpis["orders"]
    table = funnel_analysis.funnel_table(sessions)
    overall = float(table["pct_of_start"].iloc[-1])

    # 1 ---- Biggest funnel drop-off ------------------------------------------------ #
    bd = funnel_analysis.biggest_dropoff(table)
    if bd:
        problem, cause, fix, kpi = _STEP_PLAYBOOK[bd["to_stage"]]
        uplift_orders = n_orders * SCENARIO_LIFT
        impact = uplift_orders * aov if not pd.isna(aov) else 0.0
        al = bd["largest_absolute_loss"]
        ev = [f"{_pct(bd['dropoff_rate'])} of sessions that reach '{bd['from_stage']}' do not reach "
              f"'{bd['to_stage']}' ({bd['lost']:,} of {bd['from_count']:,} sessions) - the highest relative drop-off in the funnel.",
              f"Overall session conversion is {_pct(overall, 2)}."]
        if al["to_stage"] != bd["to_stage"]:
            ev.append(f"The largest absolute loss is at '{al['from_stage']}' -> '{al['to_stage']}' ({al['lost']:,} sessions).")
        recs.append(_rec(
            id="funnel", title=f"Reduce drop-off at '{bd['from_stage']}' -> '{bd['to_stage']}'", area="Conversion funnel",
            observed_problem=problem, evidence=ev, root_cause=cause, recommendation=fix,
            expected_impact=(f"Scenario: a {SCENARIO_LIFT:.0%} relative improvement at this step, with later steps and AOV "
                             f"unchanged, would add about {uplift_orders:,.0f} orders and {_money(impact)} in revenue over the "
                             "analysed period. Illustrative sensitivity, not a forecast."),
            impact_type="Estimated scenario", kpi=kpi, impact_value=impact))

    # 2 ---- Device gap -------------------------------------------------------------- #
    dev = funnel_analysis.conversion_by_dimension(sessions, "device_category")
    dev = dev[(dev["sessions"] >= MIN_SESSIONS_FOR_SEGMENT) & (dev["device_category"] != "unknown")]
    if len(dev) >= 2:
        best, worst = dev.iloc[0], dev.iloc[-1]
        ratio = safe_div(best["conversion_rate"], worst["conversion_rate"])
        separated = best["ci_low"] > worst["ci_high"]
        if ratio >= 1.25 and separated:
            gap = best["conversion_rate"] - worst["conversion_rate"]
            extra = worst["sessions"] * gap * 0.25
            impact = extra * aov if not pd.isna(aov) else 0.0
            share = worst["sessions"] / dev["sessions"].sum()
            recs.append(_rec(
                id="device", title=f"Close the {worst['device_category']} conversion gap", area="Device experience",
                observed_problem=f"{worst['device_category'].title()} sessions convert far worse than {best['device_category']} sessions.",
                evidence=[f"{worst['device_category'].title()}: {_pct(worst['conversion_rate'], 2)} "
                          f"(95% CI {_pct(worst['ci_low'], 2)}-{_pct(worst['ci_high'], 2)}) on {worst['sessions']:,.0f} sessions "
                          f"({_pct(share, 0)} of traffic) vs {best['device_category'].title()}: {_pct(best['conversion_rate'], 2)}.",
                          f"Relative gap {ratio:.2f}x; the confidence intervals do not overlap."],
                root_cause="Hypothesis: smaller-screen checkout friction (form entry, wallet / express payment support), "
                           "page performance, or different shopping intent (browse on one device, buy on another). "
                           "The data cannot separate these; cross-device behaviour is not observable with pseudo-IDs.",
                recommendation=f"Audit the {worst['device_category']} product-page-to-checkout flow: enable express payment, "
                               "simplify forms, and measure performance. Test changes with an A/B test split by device.",
                expected_impact=(f"Scenario: closing 25% of the gap to {best['device_category']} would add about {extra:,.0f} "
                                 f"purchasing sessions and {_money(impact)} in revenue over the analysed period "
                                 "(AOV held constant). Illustrative, not a forecast."),
                impact_type="Estimated scenario",
                kpi=f"{worst['device_category'].title()} conversion rate; checkout completion by device", impact_value=impact))

    # 3 ---- Channel quality -------------------------------------------------------- #
    sc = marketing_analysis.session_channel_performance(sessions, orders)
    sc = sc[sc["sessions"] >= MIN_SESSIONS_FOR_SEGMENT]
    if len(sc) >= 3 and overall > 0:
        low = sc[sc["conversion_rate"] < 0.7 * overall].sort_values("sessions", ascending=False)
        top = sc.sort_values("conversion_rate", ascending=False).iloc[0]
        if not low.empty:
            ch = low.iloc[0]
            gap = overall - ch["conversion_rate"]
            extra = ch["sessions"] * gap * 0.25
            impact = extra * aov if not pd.isna(aov) else 0.0
            recs.append(_rec(
                id="channel", title=f"Re-examine {ch['channel']} traffic quality and landing experience", area="Marketing",
                observed_problem=f"{ch['channel']} brings a large share of sessions that convert well below the site average.",
                evidence=[f"{ch['channel']}: {_pct(ch['conversion_rate'], 2)} conversion on {ch['sessions']:,.0f} sessions vs "
                          f"{_pct(overall, 2)} overall; best channel {top['channel']} at {_pct(top['conversion_rate'], 2)}.",
                          "No spend data is available, so cost efficiency (CAC / ROAS) could not be measured."],
                root_cause="Hypothesis: audience / intent mismatch, generic landing pages, or traffic that is top-of-funnel by design "
                           "(awareness channels often convert later and via other channels).",
                recommendation=f"Give {ch['channel']} dedicated landing pages and audience refinements, and judge it on assisted "
                               "conversions and CAC / ROAS once spend data is joined, before changing budget.",
                expected_impact=(f"Scenario: lifting {ch['channel']} a quarter of the way to the site average would add about "
                                 f"{extra:,.0f} purchasing sessions and {_money(impact)} (AOV constant). Illustrative."),
                impact_type="Estimated scenario",
                kpi=f"{ch['channel']} conversion rate, CAC and ROAS (needs spend data)", impact_value=impact))

    # 4 ---- Retention / repeat purchase -------------------------------------------- #
    act = retention_analysis.build_activity(sessions)
    d7 = retention_analysis.day_n_retention(act, users[users["user_id"].isin(sessions["user_id"])], 7, as_of)
    rp = retention_analysis.repeat_purchase_rate(orders)
    gaps = retention_analysis.days_between_orders(orders)
    if rp["customers"] > 0:
        rep_customers = rp["repeat_customers"]
        avg_rep_orders = safe_div(kpis["repeat_orders"], rep_customers)
        extra_customers = rp["customers"] * rp["rate"] * SCENARIO_LIFT if not pd.isna(rp["rate"]) else 0
        extra_orders = extra_customers * (avg_rep_orders if not pd.isna(avg_rep_orders) else 1)
        impact = extra_orders * aov if not pd.isna(aov) else 0.0
        ev = [f"Repeat purchase rate: {_pct(rp['rate'])} ({rep_customers:,} of {rp['customers']:,} customers placed 2+ orders).",
              f"Repeat orders generate {_pct(kpis['repeat_revenue_share'])} of revenue ({_money(kpis['repeat_purchase_revenue'])})."]
        if d7["eligible"]:
            ev.append(f"Day-7 retention: {_pct(d7['rate'])} of {d7['eligible']:,} eligible users.")
        if len(gaps):
            ev.append(f"Median time between a customer's orders: {gaps.median():.0f} days.")
        recs.append(_rec(
            id="retention", title="Build a post-purchase and win-back lifecycle programme", area="Retention",
            observed_problem="Most customers buy once; repeat behaviour is the main lever for lifetime value.",
            evidence=ev,
            root_cause="Hypothesis: no structured reason to return after the first order (no replenishment / cross-sell prompts, "
                       "no loyalty incentive) and limited re-engagement of lapsed users.",
            recommendation="Trigger a post-purchase email / app sequence timed around the observed re-order interval, "
                           "recommend complementary products from the same category, and test a first-repeat-order incentive.",
            expected_impact=(f"Scenario: a {SCENARIO_LIFT:.0%} relative increase in the repeat-purchase rate would add about "
                             f"{extra_orders:,.0f} orders and {_money(impact)} in revenue (AOV constant). Illustrative."),
            impact_type="Estimated scenario", kpi="Repeat purchase rate; day-30 retention; revenue per customer", impact_value=impact))

    # 5 ---- Revenue concentration -------------------------------------------------- #
    conc = revenue_analysis.product_concentration(order_items)
    cats = revenue_analysis.category_revenue(order_items)
    if conc["products"] >= 5 and not cats.empty:
        recs.append(_rec(
            id="assortment", title="Manage assortment concentration and long-tail discovery", area="Merchandising",
            observed_problem="Revenue depends on a limited set of products and categories.",
            evidence=[f"The top {_pct(conc['top_share_of_products'], 0)} of products ({conc['top_n']} of {conc['products']}) generate "
                      f"{_pct(conc['revenue_share'])} of revenue.",
                      f"Top category: {cats.iloc[0]['item_category']} with {_pct(cats.iloc[0]['revenue_share'])} of revenue."],
            root_cause="Hypothesis: homepage and search surface a narrow best-seller set, leaving the long tail under-exposed; "
                       "alternatively the tail simply has lower demand.",
            recommendation="Keep top sellers in stock and prominent, and test personalised / category-based recommendations "
                           "to expose the long tail.",
            expected_impact="Not estimated: sizing needs margin, inventory and catalogue-level demand data that this dataset lacks.",
            impact_type="Not estimated", kpi="Revenue share of top-20% products; recommendation click-through and attach rate"))

    # 6 ---- Run the checkout experiment properly ------------------------------------ #
    chk = table[table["stage"] == "purchase"]["step_conversion"].iloc[0]
    n_chk = int(table[table["stage"] == "begin_checkout"]["count"].iloc[0])
    if not pd.isna(chk) and 0 < chk < 0.9:
        need = ab_testing.required_sample_size(chk, SCENARIO_LIFT)
        span_days = max(1, (pd.to_datetime(sessions["session_date"]).max() - pd.to_datetime(sessions["session_date"]).min()).days + 1)
        per_day = n_chk / span_days
        weeks = safe_div(2 * need, per_day * 7) if per_day else float("nan")
        recs.append(_rec(
            id="experiment", title="Validate checkout changes with a properly powered A/B test", area="Experimentation",
            observed_problem="Changes to the checkout should be proven causally before roll-out.",
            evidence=[f"Baseline checkout completion (begin checkout -> purchase): {_pct(chk)} on {n_chk:,} checkout sessions.",
                      f"Detecting a {SCENARIO_LIFT:.0%} relative lift (alpha {config.ALPHA}, power {config.DEFAULT_POWER:.0%}) needs "
                      f"about {need:,} checkout sessions per arm."
                      + (f" At the observed volume that is roughly {weeks:.1f} weeks of traffic." if not pd.isna(weeks) else "")],
            root_cause="Not applicable - this is a process recommendation.",
            recommendation="Pre-register the hypothesis, primary metric (checkout completion), alpha and sample size; check for "
                           "sample-ratio mismatch; run for whole weeks; decide on the confidence interval, not the point estimate.",
            expected_impact="Not estimated: the A/B page in this project runs on SIMULATED data to demonstrate the method, so "
                            "it provides no evidence about real checkout performance.",
            impact_type="Not estimated", kpi="Checkout completion rate (primary); AOV and refund rate (guardrails)"))

    # 7 ---- Tracking quality -------------------------------------------------------- #
    if quality:
        q_no_tid = quality.get("purchase_events_quarantined_no_transaction_id", 0)
        q_dup = quality.get("duplicate_purchase_events_removed", 0)
        if q_no_tid or q_dup:
            recs.append(_rec(
                id="tracking", title="Fix purchase-event tracking defects", area="Data quality",
                observed_problem="Purchase tracking contains duplicates and events without a transaction id.",
                evidence=[f"{q_dup:,} duplicate purchase events were removed (same transaction_id fired again).",
                          f"{q_no_tid:,} purchase events had no transaction_id and were excluded "
                          f"({_money(quality.get('revenue_quarantined_no_transaction_id', 0))} of revenue at stake)."],
                root_cause="Hypothesis: purchase tag fires on page reload or before the order id is available.",
                recommendation="Fire the purchase event once per confirmed order, always include transaction_id, and monitor duplicates.",
                expected_impact="Not estimated: it removes a source of misreported orders and revenue rather than creating new revenue.",
                impact_type="Not estimated", kpi="Share of purchase events with a valid, unique transaction_id"))

    # Priority from estimated impact (only among recommendations that have one) -----
    sized = sorted([r for r in recs if r["impact_value"] > 0], key=lambda r: r["impact_value"], reverse=True)
    for i, r in enumerate(sized):
        r["priority"] = "High" if i == 0 else ("Medium" if i < 3 else "Low")
    for r in recs:
        if r["impact_value"] <= 0:
            r["priority"] = "Medium" if r["id"] in {"experiment", "tracking"} else "Low"
    order = {"High": 0, "Medium": 1, "Low": 2}
    return sorted(recs, key=lambda r: (order[r["priority"]], -r["impact_value"]))
