"""Visual polish layer (CSS only; no behaviour changes). Injected once from streamlit_app.py."""

import streamlit as st

CSS = """
<style>
.block-container {max-width: 1280px; padding-top: 1.6rem;}
h1 {letter-spacing: -0.02em; font-weight: 700;}
h2, h3 {letter-spacing: -0.01em;}

/* KPI cards */
[data-testid="stMetric"] {
  background: linear-gradient(180deg, rgba(15,118,110,.07), rgba(15,118,110,0));
  border: 1px solid rgba(100,116,139,.28); border-radius: 12px; padding: 14px 16px;
  transition: transform .15s ease, box-shadow .15s ease;
}
[data-testid="stMetric"]:hover {transform: translateY(-2px); box-shadow: 0 6px 18px rgba(2,6,23,.12);}
[data-testid="stMetricLabel"] {text-transform: uppercase; font-size: .70rem; letter-spacing: .06em; opacity: .75;}
[data-testid="stMetricValue"] {font-weight: 700; color: #0F766E;}

/* Bordered containers as soft cards */
[data-testid="stVerticalBlockBorderWrapper"] {border-radius: 14px;}

/* Buttons */
.stButton > button, .stDownloadButton > button {
  border-radius: 10px; font-weight: 600; transition: all .15s ease;
}
.stButton > button[kind="primary"] {
  background: linear-gradient(135deg, #0F766E, #0D9488); border: 0; box-shadow: 0 4px 14px rgba(15,118,110,.35);
}
.stButton > button:hover {transform: translateY(-1px);}

/* Tables & tabs */
[data-testid="stDataFrame"] {border-radius: 10px; overflow: hidden;}
button[data-baseweb="tab"] {font-weight: 600;}

/* Sidebar nav */
section[data-testid="stSidebar"] a[data-testid="stSidebarNavLink"] {border-radius: 8px; margin: 2px 6px;}
section[data-testid="stSidebar"] a[aria-current="page"] {background: rgba(15,118,110,.16); font-weight: 600;}

/* Hero banner */
.esg-hero {
  border-radius: 16px; padding: 22px 28px; margin-bottom: 18px; color: #F8FAFC;
  background: radial-gradient(1200px 300px at 0% 0%, #0F766E 0%, #134E4A 45%, #0F172A 100%);
  border: 1px solid rgba(255,255,255,.08);
}
.esg-hero .kicker {font-size: .72rem; letter-spacing: .14em; text-transform: uppercase; color: #5EEAD4; font-weight: 600;}
.esg-hero .title {font-size: 1.55rem; font-weight: 700; margin: 4px 0 6px; letter-spacing: -0.01em;}
.esg-hero .sub {font-size: .92rem; opacity: .85; max-width: 820px; line-height: 1.5;}
.esg-pills span {display:inline-block; margin: 10px 8px 0 0; padding: 3px 10px; border-radius: 999px;
  font-size: .72rem; font-weight: 600; background: rgba(94,234,212,.14); color: #99F6E4; border: 1px solid rgba(94,234,212,.3);}
</style>
"""

HERO = """
<div class="esg-hero">
  <div class="kicker">Impactree · ESG Assurance Workbench</div>
  <div class="title">Every ESG answer, traced to its evidence.</div>
  <div class="sub">Twelve cooperating agents extract, map, calculate and verify sustainability disclosures —
  with page-level citations, reproducible emission factors and conflicts escalated to a human, never silently resolved.</div>
  <div class="esg-pills"><span>BRSR</span><span>GRI</span><span>IFRS S2</span><span>GHG Protocol</span><span>Audit lineage</span></div>
</div>
"""


def apply_theme(show_hero: bool = False) -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    if show_hero:
        st.markdown(HERO, unsafe_allow_html=True)


# Backwards-compatible names
inject_theme = apply_theme


def hero(run_count: int = 0) -> None:
    """Banner shown above every page (run_count kept for API compatibility)."""
    st.markdown(HERO, unsafe_allow_html=True)
