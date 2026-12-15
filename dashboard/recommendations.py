"""Page 7 - Product recommendations, generated from the data in scope."""
from __future__ import annotations

import html

import streamlit as st

from analytics.recommendations import generate_recommendations
from dashboard import components as ui
from dashboard.data import Context

_IMPACT_BADGE = {"Estimated scenario": ("badge-estimate", "Estimated scenario"), "Not estimated": ("badge-none", "Not estimated")}


def _card(rec: dict) -> None:
    ev = "".join(f"<li>{html.escape(e)}</li>" for e in rec["evidence"])
    cls, label = _IMPACT_BADGE.get(rec["impact_type"], ("badge-none", rec["impact_type"]))
    prio = rec["priority"].lower()
    st.markdown(
        f"""
<div class="rec-card">
  <div class="rec-title"><span class="badge badge-{prio}">{rec['priority']} priority</span>{html.escape(rec['title'])}
     <span style="color:#6B7280;font-weight:500;font-size:0.8rem"> &nbsp;{html.escape(rec['area'])}</span></div>
  <div class="rec-label">1 &middot; Observed problem</div>
  <div class="rec-body">{html.escape(rec['observed_problem'])}</div>
  <div class="rec-label">2 &middot; Supporting evidence <span class="badge badge-measured">Measured</span></div>
  <div class="rec-body"><ul>{ev}</ul></div>
  <div class="rec-label">3 &middot; Potential root cause <span class="badge badge-hypothesis">Hypothesis</span></div>
  <div class="rec-body">{html.escape(rec['root_cause'])}</div>
  <div class="rec-label">4 &middot; Recommended product improvement</div>
  <div class="rec-body">{html.escape(rec['recommendation'])}</div>
  <div class="rec-label">5 &middot; Expected business impact <span class="badge {cls}">{label}</span></div>
  <div class="rec-body">{html.escape(rec['expected_impact'])}</div>
  <div class="rec-label">6 &middot; KPI to monitor after implementation</div>
  <div class="rec-body">{html.escape(rec['kpi'])}</div>
</div>""".replace("$", "&#36;"),
        unsafe_allow_html=True)


def render(ctx: Context) -> None:
    ui.page_header("Product recommendations", "Findings translated into actions - generated from the metrics for the current filters.")
    if ctx.sessions.empty:
        ui.empty_state()
        return
    if ctx.source.get("is_synthetic"):
        ui.banner("<b>These recommendations are computed from SYNTHETIC demo data.</b> They demonstrate the reasoning "
                  "framework; the specific problems and numbers are artefacts of the generator, not real-world findings. "
                  "Load the real GA4 export to get real recommendations.", "warn")
    st.markdown(
        '<span class="badge badge-measured">Measured</span> computed directly from the data &nbsp; '
        '<span class="badge badge-hypothesis">Hypothesis</span> a plausible cause the data cannot prove &nbsp; '
        '<span class="badge badge-estimate">Estimated scenario</span> a what-if with stated assumptions, not a forecast',
        unsafe_allow_html=True)
    st.write("")

    recs = generate_recommendations(ctx.sessions, ctx.orders, ctx.order_items, ctx.users_all, ctx.as_of, ctx.quality)
    if not recs:
        ui.empty_state("Not enough data in the current selection to derive recommendations.")
        return
    st.caption(f"{len(recs)} recommendations for {ui.fmt_int(len(ctx.sessions))} sessions in scope. "
               "Priority ranks the estimated scenario impact; items without a sizeable estimate are ranked by process importance.")
    for rec in recs:
        _card(rec)
    ui.methodology(
        "- Recommendations are produced by rules in `analytics/recommendations.py`: they select the biggest funnel leak, "
        "statistically separated device and channel gaps, retention and concentration facts from the filtered data.\n"
        "- Segment findings require at least 500 sessions; device gaps additionally need non-overlapping 95% intervals and a >=1.25x ratio.\n"
        "- Impact scenarios use a fixed +10% relative improvement (or closing 25% of a gap), hold AOV and downstream steps constant, "
        "and are labelled as estimates. They size opportunities for prioritisation; they do not predict results.\n"
        "- Anything beyond what the data shows (why users drop off) is labelled a hypothesis and should be tested.",
        label="How recommendations are generated")
