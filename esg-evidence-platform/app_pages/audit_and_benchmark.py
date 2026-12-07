"""Audit Trail, 12-Agent Schemas & Honest Mini-Benchmark page."""

from __future__ import annotations

import json
import streamlit as st

from benchmark.evaluate import run_honest_benchmark
from esg_platform.db.database import db_session, rows_to_dicts
from esg_platform.ui_helpers import fetch_agents, render_data_table

st.title(":material/analytics: Audit trail, agent registry & honest benchmark")
st.caption("Immutable audit lineage, registered 12-agent I/O schemas, and measured accuracy scores on the hand-labelled benchmark.")

tab_bench, tab_agents, tab_audit = st.tabs(
    ["Honest mini-benchmark", "12-agent registry & schemas", "Audit trail logs"]
)

with tab_bench:
    st.subheader(":material/assessment: Hand-labelled 25-metric ESG benchmark")
    st.markdown(
        "Evaluates the live extraction, semantic mapping, conflict detection, and compliance pipeline against "
        "25 hand-labelled ground-truth metrics across two test corporate BRSR reports and a planted conflict fixture."
    )
    if st.button("Run benchmark evaluation now", type="primary", icon=":material/speed:"):
        with st.spinner("Running benchmark evaluation on fresh isolated SQLite database..."):
            bench_res = run_honest_benchmark()
            st.session_state["last_benchmark_result"] = bench_res

    bench = st.session_state.get("last_benchmark_result")
    if bench:
        with st.container(horizontal=True):
            st.metric("Extraction accuracy", f"{bench['extraction_accuracy_pct']}%", border=True)
            st.metric("Questionnaire accuracy", f"{bench['questionnaire_accuracy_pct']}%", border=True)
            st.metric("Evidence coverage", f"{bench['evidence_coverage_pct']}%", border=True)
            st.metric("Conflict detection", f"{bench['conflict_detection_pct']}%", border=True)
            st.metric("Validation pass rate", f"{bench['validation_pass_rate_pct']}%", border=True)

        st.caption(f"Sample size: {bench['sample_size']} hand-labelled items · Runtime: {bench['runtime_seconds']}s")
        render_data_table(
            bench["item_results"],
            alt="Per-metric benchmark comparison results",
        )
        if bench.get("failure_analysis"):
            st.warning("\n".join(f"- {x}" for x in bench["failure_analysis"]), title="Measured failure analysis")
    else:
        st.info("Click **Run benchmark evaluation now** to compute measured accuracy scores.")

with tab_agents:
    st.subheader(":material/hub: 12 registered workflow agents")
    agents = fetch_agents()
    for ag in agents:
        with st.expander(f"{ag['display_name']} (`{ag['execution_mode']}`)", expanded=False):
            st.markdown(ag["description"])
            st.markdown(f"**Tools:** `{', '.join(json.loads(ag['tools_json']))}`")
            c1, c2 = st.columns(2)
            with c1:
                st.caption("Input JSON Schema")
                st.json(json.loads(ag["input_schema_json"]))
            with c2:
                st.caption("Output JSON Schema")
                st.json(json.loads(ag["output_schema_json"]))

with tab_audit:
    run_id = st.session_state.get("selected_run_id")
    if not run_id:
        st.info("Select or run a workflow to inspect its audit logs.")
    else:
        with db_session() as conn:
            logs = rows_to_dicts(
                conn.execute("SELECT * FROM audit_logs WHERE run_id = ? ORDER BY created_at DESC", (run_id,)).fetchall()
            )
        if logs:
            l_cols = ["created_at", "actor", "action", "entity_type", "entity_id", "details_json"]
            render_data_table(
                logs,
                columns=l_cols,
                alt="Immutable audit trail events",
            )
        else:
            st.info("No audit log events recorded for this run.")
