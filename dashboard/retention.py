"""Page 4 - Customer retention, repeat purchase and churn."""
from __future__ import annotations

import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import config
from analytics import retention_analysis as ra
from dashboard import components as ui
from dashboard.data import Context
from dashboard.theme import style_fig

P = config.PALETTE


def render(ctx: Context) -> None:
    ui.page_header("Customer retention", "How well the product brings users and buyers back.")
    users, act = ctx.users_cohort, ctx.activity_cohort
    if users.empty:
        ui.empty_state("No users were acquired in the selected period / segments.")
        return
    ui.banner(f"Retention is measured for the <b>{ui.fmt_int(len(users))} users first seen</b> in the selected date range and "
              "matching the selected first-session device, country and channel. Their activity is followed to the end of the data "
              f"({ctx.as_of:%Y-%m-%d}).", "info")

    as_of = ctx.as_of
    d = {n: ra.day_n_retention(act, users, n, as_of) for n in config.RETENTION_DAYS}
    rp = ra.repeat_purchase_rate(ctx.orders_cohort)
    rc = ra.returning_customer_pct(ctx.orders_cohort)
    window = st.slider("Churn / inactivity window (days)", 7, 60, config.CHURN_WINDOW_DAYS, key="ret_window",
                       help="A user with no session for this many days at the end of the data counts as churned.")

    ui.kpi_row([
        ("Day-1 retention", ui.fmt_pct(d[1]["rate"]), f"{ui.fmt_int(d[1]['retained'])} of {ui.fmt_int(d[1]['eligible'])} eligible"),
        ("Day-7 retention", ui.fmt_pct(d[7]["rate"]), f"{ui.fmt_int(d[7]['retained'])} of {ui.fmt_int(d[7]['eligible'])} eligible"),
        ("Day-30 retention", ui.fmt_pct(d[30]["rate"], 2), f"{ui.fmt_int(d[30]['retained'])} of {ui.fmt_int(d[30]['eligible'])} eligible"),
    ])
    st.write("")
    ch = ra.churn_summary(users, as_of, window)
    ui.kpi_row([
        ("Repeat purchase rate", ui.fmt_pct(rp["rate"]), f"{ui.fmt_int(rp['repeat_customers'])} of {ui.fmt_int(rp['customers'])} customers"),
        ("Returning customers", ui.fmt_pct(rc["pct"]), "buyers with a non-first order"),
        (f"{window}-day user churn", ui.fmt_pct(ch["churn_rate"]), f"{ui.fmt_int(ch['churned'])} of {ui.fmt_int(ch['eligible'])} eligible"),
    ])

    ui.section("Cohort retention heatmap", "Share of each signup cohort active in each later period. Blank = period not yet observable.")
    freq_label = st.radio("Cohort size", ["Weekly", "Monthly"], horizontal=True, key="ret_freq")
    freq = "W" if freq_label == "Weekly" else "M"
    res = ra.cohort_retention_matrix(act, users, freq, as_of)
    if res.matrix.empty:
        ui.empty_state("Not enough data to build cohorts.")
    else:
        m = res.matrix
        z = m.values * 100
        tail = z[:, 1:] if z.shape[1] > 1 else z
        zmax = float(np.nanmax(tail)) if np.isfinite(tail).any() and np.nanmax(tail) > 0 else 100.0
        unit = "W" if freq == "W" else "M"
        ylabels = [f"{c:%Y-%m-%d}  (n={int(res.sizes.loc[c]):,})" for c in m.index]
        fig = go.Figure(go.Heatmap(
            z=z, x=[f"{unit}+{k}" for k in m.columns], y=ylabels, zmin=0, zmax=max(zmax, 1.0),
            colorscale=[[0, "#F5F7FF"], [0.35, "#A5B4FC"], [1, "#312E81"]], xgap=2, ygap=2,
            colorbar=dict(title="%", thickness=12),
            text=[[f"{v:.1f}" if np.isfinite(v) else "" for v in row] for row in z],
            texttemplate="%{text}" if m.shape[1] <= 15 else None, textfont=dict(size=10),
            hovertemplate="Cohort %{y}<br>%{x}: %{z:.2f}% retained<extra></extra>"))
        fig.update_yaxes(autorange="reversed")
        ui.chart(style_fig(fig, max(300, 34 * len(m) + 90), f"{freq_label} cohorts - % of cohort active",
                           legend=False), key="ret_heat")
        st.caption("Colour scale is capped at the highest value after period 0 (period 0 is 100% by definition). "
                   "The most recent cohort and the last column are partially observed, and the first cohort may cover only "
                   "part of its week or month if the data starts mid-period (small n, read with care).")

    c1, c2 = st.columns(2)
    with c1:
        curve = ra.retention_curve(act, users, 30, as_of)
        curve = curve[curve["eligible"] > 0]
        fig = go.Figure(go.Scatter(x=curve["day"], y=curve["rate"] * 100, mode="lines+markers",
                                   line=dict(color=P["primary"], width=2.4), marker=dict(size=4),
                                   customdata=curve[["eligible", "retained"]],
                                   hovertemplate="Day %{x}<br>%{y:.2f}% active<br>%{customdata[1]:,} of %{customdata[0]:,} eligible<extra></extra>"))
        fig.update_yaxes(rangemode="tozero")
        ui.chart(style_fig(fig, 320, "Retention curve (exact day N)", legend=False, x_title="Days since first visit",
                           y_title="% of users active"), key="ret_curve")
    with c2:
        fig = go.Figure()
        for n, color in zip((1, 7), (P["primary"], "#0891B2")):
            tr = ra.retention_trend(act, users, n, "W", as_of)
            tr = tr[tr["eligible"] >= 30]
            fig.add_trace(go.Scatter(x=tr["cohort"], y=tr["rate"] * 100, mode="lines+markers", name=f"Day {n}",
                                     line=dict(color=color, width=2.4), marker=dict(size=4),
                                     customdata=tr[["eligible"]],
                                     hovertemplate="Cohort week of %{x|%b %d}<br>%{y:.2f}% (n=%{customdata[0]:,})<extra></extra>"))
        fig.update_yaxes(rangemode="tozero")
        ui.chart(style_fig(fig, 320, "Retention trend by weekly signup cohort", x_title="Cohort week",
                           y_title="% retained"), key="ret_trend")
        st.caption("Cohorts with fewer than 30 eligible users are hidden.")

    ui.section("Repeat purchase")
    c1, c2 = st.columns(2)
    with c1:
        pf = ra.purchase_frequency_distribution(ctx.orders_cohort)
        if pf.empty:
            ui.empty_state("No purchases from this group of users.")
        else:
            fig = go.Figure(go.Bar(x=pf["orders"].astype(str), y=pf["customers"], marker_color=P["primary"],
                                   text=[ui.fmt_pct(v) for v in pf["share"]], textposition="outside",
                                   hovertemplate="%{x} order(s)<br>%{y:,} customers<extra></extra>"))
            ui.chart(style_fig(fig, 320, "Customers by number of orders", legend=False, x_title="Orders placed",
                               y_title="Customers"), key="ret_pf")
    with c2:
        gaps = ra.days_between_orders(ctx.orders_cohort)
        if gaps.empty:
            ui.empty_state("No customer has placed a second order yet.")
        else:
            fig = px.histogram(gaps, x="days_between_orders", nbins=20, color_discrete_sequence=["#0891B2"])
            fig.update_traces(hovertemplate="%{x:.0f} days<br>%{y:,} repeat orders<extra></extra>")
            ui.chart(style_fig(fig, 320, f"Days between orders (median {gaps.median():.0f})", legend=False,
                               x_title="Days since previous order", y_title="Repeat orders"), key="ret_gap")

    ui.section("Churn analysis", f"A user is churned after {window} days with no session. Only users first seen "
                                 f"at least {window} days before the end of data are judged.")
    c1, c2 = st.columns(2)
    with c1:
        cb = ra.churn_by_dimension(users, as_of, "acquisition_channel", window)
        cb = cb[cb["eligible"] > 0].sort_values("churn_rate")
        fig = go.Figure(go.Bar(y=cb["acquisition_channel"], x=cb["churn_rate"] * 100, orientation="h",
                               marker_color="#DB2777", customdata=cb[["eligible", "churned"]],
                               hovertemplate="%{y}<br>%{x:.1f}% churned (%{customdata[1]:,} of %{customdata[0]:,})<extra></extra>"))
        fig.update_xaxes(range=[0, 100])
        ui.chart(style_fig(fig, 340, "User churn by acquisition channel", legend=False, x_title="Churn rate (%)"),
                 key="ret_churn_ch")
    with c2:
        cu = ra.customer_churn(ctx.orders_cohort, as_of, window)
        ui.kpi_row([("Customers with no order in last " + str(window) + "d", ui.fmt_pct(cu["lapse_rate"]),
                     f"{ui.fmt_int(cu['lapsed'])} of {ui.fmt_int(cu['eligible'])} eligible buyers")])
        st.write("")
        ui.callout("A high user-churn rate is normal for retail sites where most visitors are one-time browsers. "
                   "The useful comparison is <i>between</i> channels and over time, not the absolute level. "
                   "Customer figures count only buyers whose first order is at least one window old.")

    ui.methodology(
        "- **Cohort:** the period (day / ISO week / month) of a user's first-ever active day.\n"
        "- **Day-N retention (exact day):** among users old enough to be observed (first day + N <= last day of data), "
        "the share with a session on exactly first day + N. Users who are too new are excluded, not counted as lost.\n"
        "- **Cohort heatmap:** share of the cohort with a session in period offset k. Offsets that are not yet observable are blank.\n"
        "- **Repeat purchase rate:** customers with >= 2 orders / customers with >= 1 order.\n"
        "- **Returning customers:** buyers with at least one order that is not their first-ever order.\n"
        f"- **Churn:** no session in the last {window} days of data, among users first seen at least {window} days earlier.")
