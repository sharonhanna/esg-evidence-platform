"""Main Streamlit entrypoint using st.navigation & st.Page."""

from __future__ import annotations

import streamlit as st

from esg_platform.theme import apply_theme, hero
from esg_platform.ui_helpers import ensure_initialized, fetch_all_runs

st.set_page_config(
    page_title="ESG Evidence Intelligence & Assurance Platform",
    page_icon=":material/eco:",
    layout="wide",
    initial_sidebar_state="expanded",
)

ensure_initialized()
apply_theme()

with st.sidebar:
    st.markdown("### :material/eco: ESG Assurance")
    st.caption("Evidence-First Multi-Agent Intelligence")
    runs = fetch_all_runs()
    if runs:
        run_options = [r["run_id"] for r in runs]
        run_labels = {
            r["run_id"]: f"{r['run_id']} · {r['framework']} · {r['status']}" for r in runs
        }
        current = st.session_state.get("selected_run_id")
        idx = run_options.index(current) if current in run_options else 0
        chosen = st.selectbox(
            "Active workflow run",
            options=run_options,
            index=idx,
            format_func=lambda rid: run_labels.get(rid, rid),
            key="sidebar_run_selector",
        )
        st.session_state["selected_run_id"] = chosen
    else:
        st.info("No workflow runs yet. Load the demo dataset or upload documents to begin.")

pages = [
    st.Page("app_pages/overview.py", title="Documents & Overview", icon=":material/upload_file:", default=True),
    st.Page("app_pages/workflow.py", title="12-Agent Workflow", icon=":material/account_tree:"),
    st.Page("app_pages/questionnaire.py", title="ESG Questionnaire", icon=":material/fact_check:"),
    st.Page("app_pages/calculator.py", title="Emissions Calculator", icon=":material/calculate:"),
    st.Page("app_pages/conflicts.py", title="Conflicts & Approvals", icon=":material/warning:"),
    st.Page("app_pages/audit_and_benchmark.py", title="Audit Trail & Benchmark", icon=":material/analytics:"),
]

hero(len(fetch_all_runs()))
nav = st.navigation(pages)
nav.run()
