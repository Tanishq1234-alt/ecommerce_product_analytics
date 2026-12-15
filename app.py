"""E-commerce Product Analytics - Streamlit entry point.

Run:  streamlit run app.py
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config

st.set_page_config(page_title="Product Analytics", page_icon=":bar_chart:", layout="wide",
                   initial_sidebar_state="expanded")

from dashboard import behaviour, components as ui, experiments, funnel, overview, recommendations, retention, revenue
from dashboard.data import DatabaseMissing, build_context, get_tables
from dashboard.theme import CSS

st.markdown(CSS, unsafe_allow_html=True)

PAGES = {
    "Executive overview": overview,
    "User behaviour": behaviour,
    "Conversion funnel": funnel,
    "Customer retention": retention,
    "Revenue and marketing": revenue,
    "A/B testing": experiments,
    "Product recommendations": recommendations,
}


def main() -> None:
    try:
        tables = get_tables()
    except DatabaseMissing as exc:
        st.error(str(exc))
        st.code("python -m ingestion.pipeline", language="bash")
        st.stop()

    sessions = tables["sessions"]
    dmin, dmax = sessions["session_date"].min().date(), sessions["session_date"].max().date()

    with st.sidebar:
        st.markdown('<div class="brand">Product<span>Analytics</span></div>'
                    '<div class="brand-sub">E-commerce behaviour, conversion, retention &amp; revenue</div>',
                    unsafe_allow_html=True)
        st.markdown('<div class="side-label">Navigate</div>', unsafe_allow_html=True)
        page = st.radio("Page", list(PAGES), label_visibility="collapsed", key="page")

        st.markdown('<div class="side-label">Filters</div>', unsafe_allow_html=True)
        picked = st.date_input("Date range", value=(dmin, dmax), min_value=dmin, max_value=dmax, key="date_range")
        start, end = (picked if isinstance(picked, (tuple, list)) and len(picked) == 2 else (dmin, dmax))
        devices_all = sorted(sessions["device_category"].unique())
        countries_all = sorted(sessions["country"].unique())
        channels_all = sorted(sessions["channel"].unique())
        devices = st.multiselect("Device", devices_all, default=devices_all, key="f_dev")
        channels = st.multiselect("Traffic channel", channels_all, default=channels_all, key="f_ch")
        countries = st.multiselect("Country", countries_all, default=countries_all, key="f_ctry")
        st.caption(f"Data covers {dmin:%b %d, %Y} - {dmax:%b %d, %Y}.")

        if tables["source"]["is_synthetic"]:
            st.markdown('<div class="banner banner-warn" style="margin-top:10px"><b>Synthetic demo data</b><br>'
                        'Not real. See README to load the GA4 export.</div>', unsafe_allow_html=True)

    if tables["source"]["is_synthetic"]:
        ui.banner("<b>SYNTHETIC DEMO DATA.</b> The official Google Analytics 4 BigQuery sample could not be downloaded in this "
                  "environment, so the dashboard is running on generated data in the same schema. All numbers are illustrative "
                  "and are not real-world findings.", "warn")

    ctx = build_context(tables, pd.Timestamp(start), pd.Timestamp(end), devices, countries, channels)
    PAGES[page].render(ctx)


main()
