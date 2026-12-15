"""Visual system: CSS for the app shell and a consistent Plotly style."""
from __future__ import annotations

import plotly.graph_objects as go

import config

P = config.PALETTE
FONT = "Inter, 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, 'Helvetica Neue', Arial, sans-serif"

CSS = f"""
<style>
html, body, [class*="css"], .stApp {{ font-family: {FONT}; }}
.stApp {{ background: {P['background']}; }}
#MainMenu, footer {{ visibility: hidden; }}
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1400px; }}

section[data-testid="stSidebar"] {{ background: {P['surface']}; border-right: 1px solid {P['grid']}; }}
section[data-testid="stSidebar"] .block-container {{ padding-top: 1.2rem; }}
.brand {{ font-weight: 700; font-size: 1.05rem; color: {P['text']}; letter-spacing: -0.01em; }}
.brand span {{ color: {P['primary']}; }}
.brand-sub {{ color: {P['muted']}; font-size: 0.78rem; margin-bottom: 0.6rem; }}
.side-label {{ text-transform: uppercase; font-size: 0.68rem; letter-spacing: 0.08em; color: {P['muted']};
               font-weight: 600; margin: 0.9rem 0 0.2rem 0; }}

h1 {{ font-size: 1.55rem !important; font-weight: 700 !important; letter-spacing: -0.02em; color: {P['text']}; padding-bottom: 0.1rem; }}
h2, h3 {{ color: {P['text']}; letter-spacing: -0.01em; }}
.page-sub {{ color: {P['muted']}; font-size: 0.92rem; margin: -0.3rem 0 1rem 0; }}
.section-title {{ font-size: 1.0rem; font-weight: 650; color: {P['text']}; margin: 1.3rem 0 0.15rem 0; }}
.section-sub {{ color: {P['muted']}; font-size: 0.82rem; margin-bottom: 0.4rem; }}

.kpi {{ background: {P['surface']}; border: 1px solid {P['grid']}; border-radius: 10px; padding: 14px 16px; height: 100%; }}
.kpi-label {{ color: {P['muted']}; font-size: 0.74rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; }}
.kpi-value {{ color: {P['text']}; font-size: 1.65rem; font-weight: 700; letter-spacing: -0.02em; line-height: 1.25; margin-top: 2px; }}
.kpi-sub {{ color: {P['muted']}; font-size: 0.76rem; margin-top: 2px; min-height: 1.1em; }}

.banner {{ border-radius: 8px; padding: 10px 14px; font-size: 0.86rem; margin-bottom: 0.9rem; border: 1px solid; }}
.banner-warn {{ background: #FFFBEB; border-color: #FCD34D; color: #92400E; }}
.banner-info {{ background: #EEF2FF; border-color: #C7D2FE; color: #3730A3; }}
.banner-bad  {{ background: #FEF2F2; border-color: #FCA5A5; color: #991B1B; }}
.banner-good {{ background: #ECFDF5; border-color: #6EE7B7; color: #065F46; }}

.callout {{ background: {P['surface']}; border: 1px solid {P['grid']}; border-left: 4px solid {P['primary']};
            border-radius: 8px; padding: 12px 16px; margin: 0.4rem 0 0.8rem 0; font-size: 0.9rem; }}

.badge {{ display: inline-block; font-size: 0.68rem; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;
          padding: 2px 8px; border-radius: 999px; margin-right: 6px; vertical-align: middle; }}
.badge-measured {{ background: #ECFDF5; color: #065F46; }}
.badge-hypothesis {{ background: #FFFBEB; color: #92400E; }}
.badge-estimate {{ background: #EEF2FF; color: #3730A3; }}
.badge-none {{ background: #F3F4F6; color: #4B5563; }}
.badge-high {{ background: #FEE2E2; color: #991B1B; }}
.badge-medium {{ background: #FEF3C7; color: #92400E; }}
.badge-low {{ background: #E5E7EB; color: #374151; }}

.rec-card {{ background: {P['surface']}; border: 1px solid {P['grid']}; border-radius: 10px; padding: 16px 20px; margin-bottom: 14px; }}
.rec-title {{ font-size: 1.05rem; font-weight: 650; color: {P['text']}; margin-bottom: 8px; }}
.rec-label {{ font-size: 0.72rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: {P['muted']}; margin-top: 10px; }}
.rec-body {{ font-size: 0.9rem; color: {P['text']}; margin-top: 2px; }}
.rec-body ul {{ margin: 2px 0 0 0; padding-left: 1.1rem; }}

[data-testid="stDataFrame"] {{ border: 1px solid {P['grid']}; border-radius: 8px; }}
div[data-testid="stPlotlyChart"] {{ background: {P['surface']}; border: 1px solid {P['grid']}; border-radius: 10px; padding: 4px; }}
</style>
"""


def style_fig(fig: go.Figure, height: int = 340, title: str | None = None, legend: bool = True,
              x_title: str | None = None, y_title: str | None = None) -> go.Figure:
    """Apply the shared chart style (clean grid, brand colours, left-aligned title)."""
    fig.update_layout(
        template="plotly_white", height=height, colorway=config.CATEGORICAL,
        margin=dict(l=10, r=10, t=46 if title else 16, b=10),
        font=dict(family=FONT, size=12, color=P["text"]),
        title=dict(text=title, x=0.01, xanchor="left", font=dict(size=14, color=P["text"])) if title else None,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        showlegend=legend, hoverlabel=dict(font=dict(family=FONT, size=12)),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1.0, title=None),
    )
    fig.update_xaxes(showgrid=False, linecolor=P["grid"], ticks="outside", tickcolor=P["grid"],
                     title_text=x_title, title_font=dict(size=11, color=P["muted"]))
    fig.update_yaxes(gridcolor=P["grid"], zeroline=False, linecolor="rgba(0,0,0,0)",
                     title_text=y_title, title_font=dict(size=11, color=P["muted"]))
    return fig


PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}
