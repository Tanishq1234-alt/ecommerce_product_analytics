"""Reusable UI pieces: KPI cards, banners, formatters, empty states."""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from dashboard.theme import PLOTLY_CONFIG


# ------------------------------- formatters --------------------------------- #
def fmt_int(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:,.0f}"


def fmt_pct(x, digits: int = 1) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x * 100:.{digits}f}%"


def fmt_money(x, digits: int = 0) -> str:
    if x is None or pd.isna(x):
        return "n/a"
    return f"-${abs(x):,.{digits}f}" if x < 0 else f"${x:,.{digits}f}"


def fmt_float(x, digits: int = 2) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:,.{digits}f}"


# --------------------------------- layout ----------------------------------- #
def _nomath(s: str) -> str:
    """Streamlit renders $...$ as LaTeX even inside HTML blocks; use the entity instead."""
    return s.replace("$", "&#36;")


def page_header(title: str, subtitle: str) -> None:
    st.markdown(f"# {title}")
    st.markdown(f'<div class="page-sub">{html.escape(subtitle)}</div>', unsafe_allow_html=True)


def section(title: str, subtitle: str | None = None) -> None:
    st.markdown(f'<div class="section-title">{html.escape(title)}</div>', unsafe_allow_html=True)
    if subtitle:
        st.markdown(f'<div class="section-sub">{html.escape(subtitle)}</div>', unsafe_allow_html=True)


def kpi_row(items: list[tuple[str, str, str]]) -> None:
    """Render KPI cards. Each item: (label, value, sub-text)."""
    cols = st.columns(len(items))
    for col, (label, value, sub) in zip(cols, items):
        col.markdown(_nomath(
            f'<div class="kpi"><div class="kpi-label">{html.escape(label)}</div>'
            f'<div class="kpi-value">{html.escape(value)}</div>'
            f'<div class="kpi-sub">{html.escape(sub)}</div></div>'),
            unsafe_allow_html=True)


def banner(text: str, kind: str = "info") -> None:
    st.markdown(_nomath(f'<div class="banner banner-{kind}">{text}</div>'), unsafe_allow_html=True)


def callout(text: str) -> None:
    st.markdown(_nomath(f'<div class="callout">{text}</div>'), unsafe_allow_html=True)


def empty_state(message: str = "No data for the selected filters. Widen the date range or clear a filter.") -> None:
    st.info(message)


def chart(fig, key: str | None = None) -> None:
    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG, key=key)


def table(df: pd.DataFrame, height: int | None = None) -> None:
    kwargs = {"height": height} if height is not None else {}
    st.dataframe(df, width="stretch", hide_index=True, **kwargs)


def methodology(text: str, label: str = "How this is calculated") -> None:
    with st.expander(label):
        st.markdown(text)


def granularity_picker(key: str, default: str = "Day") -> str:
    """Return 'D', 'W' or 'M' from a compact radio."""
    choice = st.radio("Granularity", ["Day", "Week", "Month"], index=["Day", "Week", "Month"].index(default),
                      horizontal=True, key=key, label_visibility="collapsed")
    return {"Day": "D", "Week": "W", "Month": "M"}[choice]
