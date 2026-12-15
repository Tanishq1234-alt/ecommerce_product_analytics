"""Page 2 - User behaviour."""
from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import config
from analytics import user_analytics
from dashboard import components as ui
from dashboard.data import Context
from dashboard.theme import style_fig

P = config.PALETTE


def render(ctx: Context) -> None:
    ui.page_header("User behaviour", "Who is active, how engaged they are, and what they look at.")
    s = ctx.sessions
    if s.empty:
        ui.empty_state()
        return

    eng = user_analytics.engagement_summary(s)
    ui.kpi_row([
        ("Sessions per user", ui.fmt_float(eng["sessions_per_user"], 2), f"{ui.fmt_int(eng['sessions'])} sessions"),
        ("Events per session", ui.fmt_float(eng["events_per_session"], 1), f"median {ui.fmt_float(eng['median_events_per_session'], 0)}"),
        ("Product views", ui.fmt_int(user_analytics.product_view_total(ctx.item_events)), "view_item events"),
        ("Sessions with a product view", ui.fmt_pct(eng["product_view_session_rate"]), "share of all sessions"),
    ])

    ui.section("Active users", "Distinct users with at least one session in the period (DAU / WAU / MAU).")
    gran = ui.granularity_picker("bh_gran", "Day")
    au = user_analytics.active_users_by_period(s, gran)
    fig = go.Figure(go.Scatter(x=au["period"], y=au["active_users"], mode="lines+markers", fill="tozeroy",
                               line=dict(color=P["primary"], width=2.4), marker=dict(size=4),
                               fillcolor="rgba(79,70,229,0.08)",
                               hovertemplate="%{x|%b %d, %Y}<br>%{y:,} active users<extra></extra>"))
    name = {"D": "DAU", "W": "WAU", "M": "MAU"}[gran]
    if gran == "M" and len(au) <= 1:
        ui.empty_state("Only one month in range - choose Day or Week.")
    ui.chart(style_fig(fig, 320, f"{name} - active users", legend=False, y_title="Active users"), key="bh_au")

    left, right = st.columns(2)
    with left:
        # Always daily: summing daily user counts into weeks/months would double-count people.
        nr = user_analytics.new_vs_returning(s, ctx.users_all)
        fig = go.Figure()
        fig.add_trace(go.Bar(x=nr["date"], y=nr["new_users"], name="New", marker_color=P["primary"],
                             hovertemplate="%{x|%b %d}<br>%{y:,} new users<extra></extra>"))
        fig.add_trace(go.Bar(x=nr["date"], y=nr["returning_users"], name="Returning", marker_color="#0891B2",
                             hovertemplate="%{x|%b %d}<br>%{y:,} returning users<extra></extra>"))
        fig.update_layout(barmode="stack")
        ui.chart(style_fig(fig, 340, "New vs returning users (daily)", y_title="Active users"), key="bh_nr")
        tot_new, tot_ret = nr["new_users"].sum(), nr["returning_users"].sum()
        st.caption(f"Daily active-user-days: {ui.fmt_pct(tot_ret / (tot_new + tot_ret))} are returning users. "
                   "A user is 'new' only on their first-ever active day.")
    with right:
        et = user_analytics.engagement_trend(s, "W" if gran == "D" else gran)
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=et["period"], y=et["sessions_per_user"], name="Sessions / user",
                                 mode="lines+markers", line=dict(color=P["primary"], width=2.4),
                                 hovertemplate="%{x|%b %d, %Y}<br>%{y:.2f} sessions per user<extra></extra>"))
        fig.add_trace(go.Scatter(x=et["period"], y=et["events_per_session"], name="Events / session", yaxis="y2",
                                 mode="lines+markers", line=dict(color="#D97706", width=2.4, dash="dot"),
                                 hovertemplate="%{x|%b %d, %Y}<br>%{y:.1f} events per session<extra></extra>"))
        fig = style_fig(fig, 340, "Engagement trend" + (" (weekly)" if gran == "D" else ""), y_title="Sessions / user")
        fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False, title_text="Events / session"))
        ui.chart(fig, key="bh_eng")
        st.caption("The first period is partial and contains only first-time visitors, so sessions per user starts near 1.")

    ui.section("Most viewed products", "Ranked by view_item events; cart-per-view is add-to-cart events / views.")
    top = user_analytics.top_viewed_products(ctx.item_events, 10)
    if top.empty:
        ui.empty_state("No product views in the selected period.")
    else:
        t = top.sort_values("views")
        fig = go.Figure(go.Bar(y=t["item_name"], x=t["views"], orientation="h", marker_color=P["primary"],
                               customdata=t[["item_category", "unique_viewers", "cart_per_view"]],
                               hovertemplate="%{y} (%{customdata[0]})<br>%{x:,} views<br>"
                                             "%{customdata[1]:,} unique viewers<br>"
                                             "%{customdata[2]:.1%} cart-per-view<extra></extra>"))
        ui.chart(style_fig(fig, 380, "Top 10 products by views", legend=False, x_title="Product views"), key="bh_top")

    ui.section("Device-wise behaviour")
    d = s.groupby("device_category").agg(sessions=("session_id", "count"), users=("user_id", "nunique"),
                                         events=("n_events", "mean"), view_rate=("has_view_item", "mean")).reset_index()
    d["sessions_per_user"] = d["sessions"] / d["users"]
    c1, c2, c3 = st.columns(3)
    for col, (field, title, fmt, key) in zip(
            (c1, c2, c3),
            (("sessions_per_user", "Sessions per user", ".2f", "bh_d1"), ("events", "Events per session", ".1f", "bh_d2"),
             ("view_rate", "Sessions with a product view", ".0%", "bh_d3"))):
        with col:
            vals = d[field]
            fig = go.Figure(go.Bar(x=d["device_category"], y=vals, marker_color=config.CATEGORICAL[: len(d)],
                                   text=[format(v, fmt) for v in vals], textposition="outside",
                                   hovertemplate="%{x}<br>" + title + ": %{y:" + fmt + "}<extra></extra>"))
            fig.update_yaxes(range=[0, vals.max() * 1.2])
            ui.chart(style_fig(fig, 280, title, legend=False), key=key)

    ui.section("Engagement distributions")
    c1, c2 = st.columns(2)
    with c1:
        dist = user_analytics.sessions_per_user_distribution(s).clip(upper=10)
        fig = px.histogram(dist, x="sessions", nbins=10, color_discrete_sequence=[P["primary"]])
        fig.update_traces(hovertemplate="%{x} sessions<br>%{y:,} users<extra></extra>")
        ui.chart(style_fig(fig, 300, "Sessions per user (10 = 10 or more)", legend=False,
                           x_title="Sessions", y_title="Users"), key="bh_h1")
    with c2:
        fig = px.histogram(s, x="n_events", nbins=30, color_discrete_sequence=["#0891B2"])
        fig.update_traces(hovertemplate="%{x} events<br>%{y:,} sessions<extra></extra>")
        ui.chart(style_fig(fig, 300, "Events per session", legend=False, x_title="Events", y_title="Sessions"),
                 key="bh_h2")
