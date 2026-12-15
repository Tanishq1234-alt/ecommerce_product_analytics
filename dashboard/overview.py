"""Page 1 - Executive overview."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

import config
from analytics import funnel_analysis, retention_analysis, revenue_analysis, user_analytics
from dashboard import components as ui
from dashboard.data import Context
from dashboard.theme import style_fig


def render(ctx: Context) -> None:
    ui.page_header("Executive overview", "Headline product health for the selected period and segments.")
    s = ctx.sessions
    if s.empty:
        ui.empty_state()
        return

    n_users = s["user_id"].nunique()
    stick = user_analytics.dau_mau_ratio(s)
    rev = revenue_analysis.revenue_kpis(ctx.orders, n_users)
    conv = funnel_analysis.overall_conversion(s)
    ret = retention_analysis.returning_customer_pct(ctx.orders)

    ui.kpi_row([
        ("Total users", ui.fmt_int(n_users), f"{ui.fmt_int(len(s))} sessions"),
        ("DAU / MAU", ui.fmt_pct(stick["ratio"]),
         f"avg DAU {ui.fmt_int(stick['avg_dau'])} / MAU {ui.fmt_int(stick['mau'])} ({stick['window_days']}d)"),
        ("Total purchases", ui.fmt_int(rev["orders"]), "unique orders (de-duplicated)"),
        ("Conversion rate", ui.fmt_pct(conv, 2), "purchasing sessions / sessions"),
    ])
    st.write("")
    ui.kpi_row([
        ("Total revenue", ui.fmt_money(rev["total_revenue"]), f"{ui.fmt_money(rev['revenue_per_user'], 2)} per user"),
        ("Average order value", ui.fmt_money(rev["aov"], 2), "revenue / unique orders"),
        ("Returning customers", ui.fmt_pct(ret["pct"]),
         f"{ui.fmt_int(ret['returning_customers'])} of {ui.fmt_int(ret['customers'])} buyers"),
    ])

    ui.section("Trends")
    gran = ui.granularity_picker("ov_gran", "Week")
    left, right = st.columns(2)
    with left:
        au = user_analytics.active_users_by_period(s, gran)
        label = {"D": "Daily", "W": "Weekly", "M": "Monthly"}[gran]
        fig = go.Figure(go.Scatter(x=au["period"], y=au["active_users"], mode="lines+markers",
                                   line=dict(color=config.PALETTE["primary"], width=2.4), marker=dict(size=4),
                                   hovertemplate="%{x|%b %d, %Y}<br>%{y:,} active users<extra></extra>"))
        ui.chart(style_fig(fig, 320, f"{label} active users", legend=False, y_title="Active users"), key="ov_au")
    with right:
        rt = revenue_analysis.revenue_trend(ctx.orders, gran)
        if rt.empty:
            ui.empty_state("No purchases in the selected period.")
        else:
            fig = go.Figure(go.Bar(x=rt["period"], y=rt["revenue"], marker_color=config.PALETTE["primary_light"],
                                   name="Revenue", customdata=rt[["orders"]],
                                   hovertemplate="%{x|%b %d, %Y}<br>$%{y:,.0f} revenue<br>%{customdata[0]} orders<extra></extra>"))
            if gran == "D":
                fig.add_trace(go.Scatter(x=rt["period"], y=rt["revenue_ma"], mode="lines", name="7-day average",
                                         line=dict(color=config.PALETTE["primary"], width=2.4),
                                         hovertemplate="$%{y:,.0f} 7-day avg<extra></extra>"))
            ui.chart(style_fig(fig, 320, "Revenue", y_title="Revenue ($)"), key="ov_rev")

    left, right = st.columns([3, 2])
    with left:
        ct = funnel_analysis.conversion_trend(s, gran if gran != "D" else "W")
        fig = go.Figure(go.Scatter(x=ct["period"], y=ct["conversion_rate"] * 100, mode="lines+markers",
                                   line=dict(color=config.PALETTE["positive"], width=2.4), marker=dict(size=4),
                                   customdata=ct[["sessions", "purchasing_sessions"]],
                                   hovertemplate="%{x|%b %d, %Y}<br>%{y:.2f}% conversion<br>"
                                                 "%{customdata[1]:,} of %{customdata[0]:,} sessions<extra></extra>"))
        fig.update_yaxes(rangemode="tozero")
        ui.chart(style_fig(fig, 320, "Session conversion rate" + (" (weekly)" if gran == "D" else ""),
                           legend=False, y_title="Conversion (%)"), key="ov_conv")
    with right:
        dev = s.groupby("device_category").size().rename("sessions").reset_index()
        fig = go.Figure(go.Pie(labels=dev["device_category"], values=dev["sessions"], hole=0.62, sort=True,
                               marker=dict(colors=config.CATEGORICAL), textinfo="percent",
                               hovertemplate="%{label}<br>%{value:,} sessions (%{percent})<extra></extra>"))
        fig = style_fig(fig, 320, "Sessions by device")
        fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.02, xanchor="center", x=0.5))
        ui.chart(fig, key="ov_dev")

    ch = s.groupby("channel").agg(sessions=("session_id", "count"), purchases=("has_purchase", "sum")).reset_index()
    ch["share"] = ch["sessions"] / ch["sessions"].sum()
    ch["conv"] = ch["purchases"] / ch["sessions"]
    ch = ch.sort_values("sessions")
    fig = go.Figure(go.Bar(y=ch["channel"], x=ch["share"] * 100, orientation="h",
                           marker_color=config.PALETTE["primary"],
                           text=[f"{v * 100:.1f}%" for v in ch["share"]], textposition="outside",
                           customdata=ch[["sessions", "conv"]],
                           hovertemplate="%{y}<br>%{customdata[0]:,} sessions (%{x:.1f}%)<br>"
                                         "conversion %{customdata[1]:.2%}<extra></extra>"))
    fig.update_xaxes(range=[0, ch["share"].max() * 100 * 1.18])
    ui.chart(style_fig(fig, 340, "Traffic by channel (share of sessions)", legend=False,
                       x_title="Share of sessions (%)"), key="ov_ch")

    with st.expander("Data source and data-quality checks"):
        st.markdown(f"**Source:** {ctx.source.get('description', 'n/a')}  \n**Files:** {', '.join(ctx.source.get('files', []))}")
        q = ctx.quality
        if q:
            rows = [
                ("Raw rows read", q.get("rows_raw")),
                ("Exact duplicate rows removed", q.get("rows_dropped_exact_duplicates")),
                ("Timestamps imputed from event_date", q.get("timestamps_imputed_from_event_date")),
                ("Duplicate purchase events removed (same transaction_id)", q.get("duplicate_purchase_events_removed")),
                ("Purchase events quarantined (no transaction_id)", q.get("purchase_events_quarantined_no_transaction_id")),
                ("Sessions with unknown device", q.get("unknown_device_sessions")),
                ("Orders whose event revenue differs >1% from item total", q.get("orders_revenue_vs_items_mismatch_over_1pct")),
            ]
            import pandas as pd
            st.dataframe(pd.DataFrame(rows, columns=["Check", "Count"]).astype({"Count": "string"}),
                         width="stretch", hide_index=True)
