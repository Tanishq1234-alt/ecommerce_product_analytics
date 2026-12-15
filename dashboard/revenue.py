"""Page 5 - Revenue and marketing."""
from __future__ import annotations

import io

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import config
from analytics import marketing_analysis as ma
from analytics import revenue_analysis as rv
from dashboard import components as ui
from dashboard.data import Context
from dashboard.theme import style_fig

P = config.PALETTE


def _load_spend() -> pd.DataFrame | None:
    """Optional marketing spend: data/raw/marketing_spend.csv or an uploaded CSV (channel, spend)."""
    up = st.file_uploader("Optional: upload channel spend (CSV with columns `channel`, `spend`)", type="csv", key="spend_up")
    if up is not None:
        try:
            return pd.read_csv(io.BytesIO(up.getvalue()))
        except Exception as exc:  # malformed upload must not crash the page
            st.error(f"Could not read the uploaded file: {exc}")
            return None
    if config.MARKETING_SPEND_PATH.exists():
        return pd.read_csv(config.MARKETING_SPEND_PATH)
    return None


def render(ctx: Context) -> None:
    ui.page_header("Revenue and marketing", "What is selling, who is buying, and which channels bring valuable users.")
    s, o = ctx.sessions, ctx.orders
    if s.empty:
        ui.empty_state()
        return
    kp = rv.revenue_kpis(o, s["user_id"].nunique())
    ui.kpi_row([
        ("Total revenue", ui.fmt_money(kp["total_revenue"]), f"{ui.fmt_int(kp['orders'])} orders"),
        ("Average order value", ui.fmt_money(kp["aov"], 2), "revenue / unique orders"),
        ("Revenue per user", ui.fmt_money(kp["revenue_per_user"], 2), "all active users"),
        ("Revenue per buyer", ui.fmt_money(kp["revenue_per_purchasing_customer"], 2),
         f"{ui.fmt_int(kp['purchasing_customers'])} purchasing customers"),
        ("Repeat-order revenue", ui.fmt_money(kp["repeat_purchase_revenue"]),
         f"{ui.fmt_pct(kp['repeat_revenue_share'])} of revenue"),
    ])
    if o.empty:
        ui.empty_state("No purchases in the selected period - revenue charts are unavailable.")
        _marketing(ctx)
        return

    ui.section("Revenue and order value")
    gran = ui.granularity_picker("rv_gran", "Week")
    rt = rv.revenue_trend(o, gran)
    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure(go.Bar(x=rt["period"], y=rt["revenue"], marker_color=P["primary"], customdata=rt[["orders"]],
                               hovertemplate="%{x|%b %d, %Y}<br>$%{y:,.0f}<br>%{customdata[0]} orders<extra></extra>"))
        if gran == "D":
            fig.add_trace(go.Scatter(x=rt["period"], y=rt["revenue_ma"], mode="lines", name="7-day avg",
                                     line=dict(color="#D97706", width=2.2)))
        ui.chart(style_fig(fig, 320, "Revenue trend", legend=False, y_title="Revenue ($)"), key="rv_trend")
    with c2:
        fig = go.Figure(go.Scatter(x=rt["period"], y=rt["aov"], mode="lines+markers", line=dict(color="#0891B2", width=2.4),
                                   marker=dict(size=4), connectgaps=False,
                                   hovertemplate="%{x|%b %d, %Y}<br>AOV $%{y:,.2f}<extra></extra>"))
        ui.chart(style_fig(fig, 320, "Average order value", legend=False, y_title="AOV ($)"), key="rv_aov")

    c1, c2 = st.columns(2)
    with c1:
        fig = px.histogram(o, x="revenue", nbins=30, color_discrete_sequence=[P["primary"]])
        fig.add_vline(x=kp["aov"], line_dash="dash", line_color=P["negative"],
                      annotation_text=f"mean ${kp['aov']:.2f}", annotation_position="top right")
        fig.update_traces(hovertemplate="$%{x:,.0f}<br>%{y:,} orders<extra></extra>")
        ui.chart(style_fig(fig, 320, "Order value distribution", legend=False, x_title="Order value ($)",
                           y_title="Orders"), key="rv_hist")
        st.caption(f"Median order value ${o['revenue'].median():,.2f} vs mean ${kp['aov']:,.2f}: "
                   "a few large orders pull the mean up.")
    with c2:
        rb = rv.revenue_by_session_attribute(o, s, "device_category")
        fig = go.Figure(go.Bar(x=rb["device_category"], y=rb["aov"], marker_color=config.CATEGORICAL[: len(rb)],
                               text=[ui.fmt_money(v, 2) for v in rb["aov"]], textposition="outside",
                               customdata=rb[["orders", "revenue"]],
                               hovertemplate="%{x}<br>AOV $%{y:,.2f}<br>%{customdata[0]:,} orders<extra></extra>"))
        ui.chart(style_fig(fig, 320, "AOV by device", legend=False, y_title="AOV ($)"), key="rv_aov_dev")

    ui.section("Category and product performance")
    cat = rv.category_revenue(ctx.order_items)
    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure()
        fig.add_trace(go.Bar(x=cat["item_category"], y=cat["revenue"], name="Revenue", marker_color=P["primary"],
                             customdata=cat[["revenue_share", "units", "orders"]],
                             hovertemplate="%{x}<br>$%{y:,.0f} (%{customdata[0]:.1%})<br>%{customdata[1]:,.0f} units<extra></extra>"))
        fig.add_trace(go.Scatter(x=cat["item_category"], y=cat["cumulative_share"] * 100, name="Cumulative share", yaxis="y2",
                                 mode="lines+markers", line=dict(color="#D97706", width=2),
                                 hovertemplate="%{y:.0f}% cumulative<extra></extra>"))
        fig = style_fig(fig, 340, "Revenue by category (Pareto)", y_title="Revenue ($)")
        fig.update_layout(yaxis2=dict(overlaying="y", side="right", range=[0, 105], showgrid=False,
                                      tickvals=[0, 25, 50, 75, 100], ticksuffix="%", title_text="Cumulative share"))
        ui.chart(fig, key="rv_cat")
    with c2:
        top = rv.top_products(ctx.order_items, 10).sort_values("revenue")
        fig = go.Figure(go.Bar(y=top["item_name"], x=top["revenue"], orientation="h", marker_color="#0891B2",
                               customdata=top[["item_category", "units", "revenue_share"]],
                               hovertemplate="%{y} (%{customdata[0]})<br>$%{x:,.0f} - %{customdata[1]:,.0f} units<br>"
                                             "%{customdata[2]:.1%} of revenue<extra></extra>"))
        ui.chart(style_fig(fig, 340, "Top 10 products by revenue", legend=False, x_title="Revenue ($)"), key="rv_top")

    _marketing(ctx)


def _marketing(ctx: Context) -> None:
    s, o = ctx.sessions, ctx.orders
    ui.section("Acquisition channel performance",
               "Session channel = where each visit came from. Acquisition channel = a user's first-touch channel (revenue to date).")
    sc = ma.session_channel_performance(s, o)
    acq = ma.acquisition_channel_performance(ctx.users_cohort, ctx.orders_cohort)

    tab1, tab2 = st.tabs(["Session channel (conversion now)", "Acquisition channel (user value)"])
    with tab1:
        c1, c2 = st.columns(2)
        with c1:
            d = sc.sort_values("revenue")
            fig = go.Figure(go.Bar(y=d["channel"], x=d["revenue"], orientation="h", marker_color=P["primary"],
                                   customdata=d[["sessions", "purchases", "conversion_rate"]],
                                   hovertemplate="%{y}<br>$%{x:,.0f} revenue<br>%{customdata[0]:,} sessions, "
                                                 "%{customdata[1]:,} purchases<br>%{customdata[2]:.2%} conversion<extra></extra>"))
            ui.chart(style_fig(fig, 360, "Revenue by session channel", legend=False, x_title="Revenue ($)"), key="mk_rev")
        with c2:
            d = sc.sort_values("conversion_rate")
            fig = go.Figure(go.Bar(y=d["channel"], x=d["conversion_rate"] * 100, orientation="h", marker_color=P["positive"],
                                   customdata=d[["sessions"]],
                                   hovertemplate="%{y}<br>%{x:.2f}% conversion<br>%{customdata[0]:,} sessions<extra></extra>"))
            ui.chart(style_fig(fig, 360, "Conversion rate by session channel", legend=False, x_title="Conversion (%)"),
                     key="mk_conv")
        disp = sc.assign(Channel=sc["channel"], Users=sc["users"].map(ui.fmt_int), Sessions=sc["sessions"].map(ui.fmt_int),
                         Purchases=sc["purchases"].map(ui.fmt_int), Conversion=sc["conversion_rate"].map(lambda v: ui.fmt_pct(v, 2)),
                         Revenue=sc["revenue"].map(ui.fmt_money), **{"Revenue / session": sc["revenue_per_session"].map(lambda v: ui.fmt_money(v, 2))})
        ui.table(disp[["Channel", "Users", "Sessions", "Purchases", "Conversion", "Revenue", "Revenue / session"]])
    with tab2:
        if acq.empty:
            ui.empty_state("No users acquired in the selected period / segments.")
        else:
            c1, c2 = st.columns(2)
            with c1:
                d = acq.sort_values("arpu")
                fig = go.Figure(go.Bar(y=d["acquisition_channel"], x=d["arpu"], orientation="h", marker_color="#7C3AED",
                                       customdata=d[["users", "purchasers", "revenue"]],
                                       hovertemplate="%{y}<br>ARPU $%{x:,.2f}<br>%{customdata[0]:,} users, "
                                                     "%{customdata[1]:,} purchasers<br>$%{customdata[2]:,.0f} revenue<extra></extra>"))
                ui.chart(style_fig(fig, 360, "Average revenue per user (ARPU) by acquisition channel", legend=False,
                                   x_title="ARPU ($)"), key="mk_arpu")
            with c2:
                d = acq.sort_values("share_of_users")
                fig = go.Figure()
                fig.add_trace(go.Bar(y=d["acquisition_channel"], x=d["share_of_users"] * 100, name="Share of users",
                                     orientation="h", marker_color=P["primary_light"]))
                fig.add_trace(go.Bar(y=d["acquisition_channel"], x=d["share_of_revenue"] * 100, name="Share of revenue",
                                     orientation="h", marker_color=P["primary"]))
                fig.update_layout(barmode="group")
                ui.chart(style_fig(fig, 360, "Revenue contribution vs user share", x_title="% of total"), key="mk_share")
            disp = acq.assign(Channel=acq["acquisition_channel"], Users=acq["users"].map(ui.fmt_int),
                              Purchasers=acq["purchasers"].map(ui.fmt_int),
                              **{"User conversion": acq["user_conversion_rate"].map(lambda v: ui.fmt_pct(v, 2)),
                                 "Revenue": acq["revenue"].map(ui.fmt_money), "ARPU": acq["arpu"].map(lambda v: ui.fmt_money(v, 2)),
                                 "Repeat buyers": acq["repeat_purchaser_share"].map(ui.fmt_pct)})
            ui.table(disp[["Channel", "Users", "Purchasers", "User conversion", "Revenue", "ARPU", "Repeat buyers"]])
            st.caption("Revenue is to date: channels that acquired users earlier have had longer to earn. "
                       "Small channels have wide uncertainty; interpret differences cautiously.")

            best = acq[acq["users"] >= 200].head(1)
            if not best.empty:
                b = best.iloc[0]
                ui.callout(f"<b>Highest-value acquisition channel (>=200 users): {b['acquisition_channel']}</b> - "
                           f"{ui.fmt_money(b['arpu'], 2)} per user and {ui.fmt_pct(b['user_conversion_rate'])} of users purchase, "
                           f"vs {ui.fmt_money(acq['revenue'].sum() / acq['users'].sum(), 2)} per user across all channels. "
                           "This is a statement about <i>value</i>, not <i>efficiency</i>: without spend data it does not show "
                           "which channel is the best investment.")

    ui.section("CAC and ROAS")
    spend = _load_spend()
    result = ma.cac_roas(acq, spend)
    if result is None:
        ui.banner(ma.SPEND_UNAVAILABLE_MESSAGE, "warn")
    else:
        disp = result.assign(Spend=result["spend"].map(ui.fmt_money), CAC=result["cac"].map(lambda v: ui.fmt_money(v, 2)),
                             ROAS=result["roas"].map(lambda v: f"{v:.2f}x"), Revenue=result["revenue"].map(ui.fmt_money),
                             Users=result["users"].map(ui.fmt_int), Channel=result["acquisition_channel"])
        ui.table(disp[["Channel", "Spend", "Users", "CAC", "Revenue", "ROAS"]])
