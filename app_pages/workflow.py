"""12-Agent LangGraph Workflow Execution, Observability & Failure Recovery page."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from esg_platform.agents.workflow import resume_esg_workflow, run_esg_workflow
from esg_platform.db.database import db_session, rows_to_dicts
from esg_platform.services.document_extractor import parse_questionnaire_file
from esg_platform.ui_helpers import fetch_agents, fetch_documents, fetch_run_summary, render_data_table, status_badge_markdown

st.title(":material/account_tree: 12-agent autonomous LangGraph workflow")
st.caption("Execute all 12 registered agents with SQLite checkpointing, real latency/error logging, and failure recovery.")

agents = fetch_agents()
docs = fetch_documents()
agent_ids = [a["agent_id"] for a in agents]

with st.container(border=True):
    st.subheader(":material/play_circle: Launch or simulate failure")
    with st.form("workflow_launch_form"):
        c1, c2, c3 = st.columns([2, 1, 1])
        with c1:
            objective = st.text_input(
                "ESG objective",
                value="Extract evidence, compute Scope 1/2/3 emissions, detect conflicts, and assure BRSR disclosures.",
            )
            company = st.text_input("Company filter", value="Vardhman Precision Tech Ltd")
        with c2:
            framework = st.segmented_control(
                "Target framework",
                options=["BRSR", "GRI", "IFRS S2"],
                default="BRSR",
            )
            reporting_year = st.text_input("Reporting period", value="FY2024-25")
        with c3:
            inject_fail = st.selectbox(
                "Simulate agent failure (chaos test)",
                options=["(None — normal run)"] + agent_ids,
                index=0,
                help="Injects a controlled exception inside the chosen LangGraph node to test SQLite checkpoint & resume.",
            )
            csv_docs = [d for d in docs if d["file_type"] in ("csv", "xlsx") and "question" in d["filename"].lower()]
            q_choices = ["(Built-in 25-question BRSR/GRI set)"] + [d["filename"] for d in csv_docs]
            q_choice = st.selectbox("Questionnaire source", options=q_choices)

        run_btn = st.form_submit_button("Run 12-agent workflow", type="primary", icon=":material/rocket_launch:", width="stretch")
        if run_btn:
            if not docs:
                st.error("Upload documents or load the BRSR demo dataset first.")
            else:
                questions = None
                if q_choice != "(Built-in 25-question BRSR/GRI set)":
                    matched = next((d for d in csv_docs if d["filename"] == q_choice), None)
                    if matched:
                        questions = parse_questionnaire_file(Path(matched["file_path"]))
                doc_ids = [d["id"] for d in docs if d["file_type"] != "csv"]
                fail_node = "" if inject_fail.startswith("(None") else inject_fail
                with st.spinner("Executing 12-agent LangGraph pipeline..."):
                    result = run_esg_workflow(
                        objective=objective,
                        framework=framework or "BRSR",
                        company=company,
                        reporting_year=reporting_year,
                        document_ids=doc_ids,
                        questions=questions,
                        inject_failure_node=fail_node,
                    )
                st.session_state["selected_run_id"] = result["run_id"]
                if result["status"] == "FAILED":
                    st.error(result["error_message"], title=f"Workflow paused at failed node: {result['failed_node']}")
                else:
                    st.success(f"Workflow {result['run_id']} completed all 12 agents.", title="Execution complete")
                st.rerun()

selected_run_id = st.session_state.get("selected_run_id")
summary = fetch_run_summary(selected_run_id)
run_row = summary.get("run")

if run_row:
    if run_row["status"] == "FAILED":
        with st.container(border=True):
            st.error(
                f"Node `{run_row['failed_node']}` failed: {run_row['error_message']}\n\n"
                f"LangGraph checkpoint thread `{run_row['checkpoint_thread_id']}` preserved all upstream state.",
                title="Checkpoint ready for recovery",
            )
            if st.button("Resume workflow from SQLite checkpoint", type="primary", icon=":material/restart_alt:"):
                with st.spinner("Resuming workflow from saved LangGraph checkpoint..."):
                    res = resume_esg_workflow(run_row["run_id"])
                st.success(
                    f"Recovered `{res['resumed_failed_node']}` and completed workflow `{res['run_id']}`.",
                    title="Workflow recovered",
                )
                st.rerun()

    with db_session() as conn:
        exec_rows = rows_to_dicts(
            conn.execute(
                """
                SELECT ae.*, ar.display_name, ar.step_order, ar.execution_mode
                FROM agent_executions ae
                JOIN agent_registry ar ON ae.agent_id = ar.agent_id
                WHERE ae.run_id = ?
                ORDER BY ar.step_order ASC, ae.attempt ASC
                """,
                (selected_run_id,),
            ).fetchall()
        )

    with st.container(border=True):
        c_head, c_badge = st.columns([3, 1])
        with c_head:
            st.subheader(f":material/timeline: Agent execution timeline ({selected_run_id})")
        with c_badge:
            st.markdown(f"**Run status:** {status_badge_markdown(run_row['status'])}")

        if exec_rows:
            chart_rows = [
                {
                    "display_name": r["display_name"],
                    "latency_ms": r["latency_ms"],
                    "status": r["status"],
                    "attempt": r["attempt"],
                }
                for r in exec_rows
            ]
            st.echarts_chart(
                {
                    "tooltip": {"trigger": "axis"},
                    "dataset": {"source": chart_rows},
                    "xAxis": {"type": "category", "axisLabel": {"rotate": 25}},
                    "yAxis": {"type": "value", "name": "Latency (ms)"},
                    "series": [{"type": "bar", "encode": {"x": "display_name", "y": "latency_ms"}}],
                },
                alt="Per-agent execution latency in milliseconds",
            )

            display_cols = [
                "step_order",
                "display_name",
                "execution_mode",
                "status",
                "attempt",
                "latency_ms",
                "tokens_input",
                "tokens_output",
                "output_summary_json",
                "error_message",
            ]
            render_data_table(
                exec_rows,
                columns=display_cols,
                alt="12-agent execution trace table",
            )
else:
    st.info("No workflow run selected yet. Launch the 12-agent workflow above.")
