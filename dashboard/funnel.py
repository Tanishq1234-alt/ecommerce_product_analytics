"""Page 3 - Conversion funnel."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import config
from analytics import funnel_analysis as fa
from dashboard import components as ui
from dashboard.data import Context
from dashboard.theme import style_fig

P = config.PALETTE


def _step_heatmap(long: pd.DataFrame, dim: str, key: str, title: str) -> None:
    steps = long[long["stage"] != "session_start"]
    pivot = steps.pivot(index=dim, columns="label", values="step_conversion")
    pivot = pivot[[l for l in fa.STAGE_LABELS.values() if l in pivot.columns]]
    fig = go.Figure(go.Heatmap(
        z=pivot.values * 100, x=pivot.columns, y=pivot.index, colorscale=[[0, "#EEF2FF"], [1, "#4338CA"]],
        text=[[f"{v * 100:.1f}%" if pd.notna(v) else "" for v in row] for row in pivot.values],
        texttemplate="%{text}", showscale=False,
        hovertemplate=f"%{{y}}<br>step into %{{x}}: %{{z:.1f}}%<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    ui.chart(style_fig(fig, 60 + 46 * len(pivot), title, legend=False), key=key)


def render(ctx: Context) -> None:
    ui.page_header("Conversion funnel", "Where sessions are lost between landing and purchase.")
    s = ctx.sessions
    if s.empty:
        ui.empty_state()
        return

    level = st.radio("Unit of analysis", ["Session", "User"], horizontal=True, key="fn_level",
                     help="Session: each visit counts separately. User: a user reaches a stage if any of their sessions did.")
    lvl = level.lower()
    table = fa.funnel_table(s, lvl)
    if table["count"].iloc[0] == 0:
        ui.empty_state()
        return
    overall = table["pct_of_start"].iloc[-1]
    bd = fa.biggest_dropoff(table)

    ui.kpi_row([
        (f"{level}s entering funnel", ui.fmt_int(table["count"].iloc[0]), "stage 1: every " + lvl),
        ("Overall conversion", ui.fmt_pct(overall, 2), f"{ui.fmt_int(table['count'].iloc[-1])} purchasing {lvl}s"),
        ("Biggest drop-off", ui.fmt_pct(bd["dropoff_rate"]) if bd else "n/a",
         f"{bd['from_stage']} -> {bd['to_stage']}" if bd else ""),
        ("Sessions lost there", ui.fmt_int(bd["lost"]) if bd else "n/a", "at the biggest drop-off"),
    ])

    st.write("")
    left, right = st.columns([3, 2])
    with left:
        fig = go.Figure(go.Funnel(
            y=table["label"], x=table["count"], textposition="inside", textinfo="value+percent initial",
            marker=dict(color=[P["primary"], "#6366F1", "#818CF8", "#A5B4FC", P["positive"]]),
            connector=dict(line=dict(color=P["grid"], width=1)),
            customdata=table[["step_conversion", "step_dropoff"]].fillna(0),
            hovertemplate="%{y}<br>%{x:,} (%{percentInitial:.1%} of start)<br>"
                          "step conversion %{customdata[0]:.1%}<br>drop-off %{customdata[1]:.1%}<extra></extra>"))
        ui.chart(style_fig(fig, 380, f"{level}-level funnel", legend=False), key="fn_funnel")
    with right:
        ui.section("Stage metrics")
        disp = table.assign(
            Stage=table["label"], Count=table["count"].map(ui.fmt_int),
            **{"Step conversion": table["step_conversion"].map(ui.fmt_pct),
               "Drop-off": table["step_dropoff"].map(ui.fmt_pct),
               "% of start": table["pct_of_start"].map(lambda v: ui.fmt_pct(v, 2))})
        ui.table(disp[["Stage", "Count", "Step conversion", "Drop-off", "% of start"]])

    if bd:
        extra = ""
        al = bd["largest_absolute_loss"]
        if al["to_stage"] != bd["to_stage"]:
            extra = f" The largest <b>absolute</b> loss is {al['from_stage']} -> {al['to_stage']} ({ui.fmt_int(al['lost'])})."
        ui.callout(f"<b>Biggest drop-off:</b> {ui.fmt_pct(bd['dropoff_rate'])} of {lvl}s that reach "
                   f"<b>{bd['from_stage']}</b> never reach <b>{bd['to_stage']}</b> "
                   f"({ui.fmt_int(bd['lost'])} of {ui.fmt_int(bd['from_count'])}).{extra} "
                   "See the Recommendations page for the product implications.")

    ui.section("Device comparison", "Session-level funnel for each device category.")
    dev = fa.funnel_by_dimension(s, "device_category")
    dev = dev[dev["device_category"] != "unknown"] if (dev["device_category"] != "unknown").any() else dev
    c1, c2 = st.columns([3, 2])
    with c1:
        fig = px.bar(dev, x="label", y=dev["pct_of_start"] * 100, color="device_category", barmode="group",
                     color_discrete_sequence=config.CATEGORICAL, custom_data=["count", "step_conversion"])
        fig.update_traces(hovertemplate="%{fullData.name} - %{x}<br>%{y:.2f}% of sessions (%{customdata[0]:,})<extra></extra>")
        ui.chart(style_fig(fig, 340, "Share of sessions reaching each stage", x_title=None, y_title="% of sessions"),
                 key="fn_dev_bar")
    with c2:
        _step_heatmap(dev, "device_category", "fn_dev_heat", "Step conversion by device")
    cd = fa.conversion_by_dimension(s, "device_category")
    cd_disp = cd.assign(Device=cd["device_category"], Sessions=cd["sessions"].map(ui.fmt_int),
                        Purchases=cd["purchasing_sessions"].map(ui.fmt_int),
                        **{"Conversion": cd["conversion_rate"].map(lambda v: ui.fmt_pct(v, 2)),
                           "95% CI": [f"{ui.fmt_pct(a, 2)} - {ui.fmt_pct(b, 2)}" for a, b in zip(cd["ci_low"], cd["ci_high"])]})
    ui.table(cd_disp[["Device", "Sessions", "Purchases", "Conversion", "95% CI"]])

    ui.section("Traffic channel comparison", "Overall session conversion by channel with 95% Wilson confidence intervals.")
    cc = fa.conversion_by_dimension(s, "channel").sort_values("conversion_rate")
    fig = go.Figure(go.Bar(
        y=cc["channel"], x=cc["conversion_rate"] * 100, orientation="h", marker_color=P["primary"],
        error_x=dict(type="data", symmetric=False, array=(cc["ci_high"] - cc["conversion_rate"]) * 100,
                     arrayminus=(cc["conversion_rate"] - cc["ci_low"]) * 100, color=P["muted"], thickness=1.2),
        customdata=cc[["sessions", "purchasing_sessions"]],
        hovertemplate="%{y}<br>%{x:.2f}% conversion<br>%{customdata[1]:,} of %{customdata[0]:,} sessions<extra></extra>"))
    c1, c2 = st.columns([3, 2])
    with c1:
        ui.chart(style_fig(fig, 380, "Conversion rate by channel", legend=False, x_title="Session conversion (%)"),
                 key="fn_ch_bar")
    with c2:
        ch = fa.funnel_by_dimension(s, "channel")
        _step_heatmap(ch, "channel", "fn_ch_heat", "Step conversion by channel")
    st.caption("Wide intervals mean few sessions: treat small-channel differences cautiously.")

    ui.methodology(
        "- **Unit:** each *session* (or *user*, if selected) is one observation.\n"
        "- **Cumulative stages:** an observation counts at a stage only if it also reached every earlier stage, so counts never increase "
        "down the funnel.\n"
        "- **Step conversion** = count(stage) / count(previous stage); **drop-off** = 1 - step conversion.\n"
        "- **Overall conversion** = purchases / stage-1 observations.\n"
        "- **Biggest drop-off** is the transition with the highest *relative* drop-off; the largest *absolute* loss can differ.\n"
        "- Stage 1 is every session, whether or not a `session_start` event was captured.")
