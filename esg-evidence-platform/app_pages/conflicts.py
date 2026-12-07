"""Conflicts & Human Approval Queue page."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from esg_platform.agents.workflow import resolve_conflict_and_update
from esg_platform.db.database import db_session, rows_to_dicts
from esg_platform.services.document_extractor import render_pdf_page_with_highlight
from esg_platform.ui_helpers import fetch_evidence_chunk, status_badge_markdown

st.title(":material/warning: Conflict detection & human approval queue")
st.caption(
    "When independent sources disagree (e.g., BRSR PDF vs Utility Spreadsheet), the Verification Agent "
    "never silently picks a value. It escalates both records for human sign-off."
)

run_id = st.session_state.get("selected_run_id")
if not run_id:
    st.info("Run the 12-agent workflow first to inspect cross-source verification results.")
    st.stop()

with db_session() as conn:
    conflicts = rows_to_dicts(conn.execute("SELECT * FROM conflicts WHERE run_id = ?", (run_id,)).fetchall())

if not conflicts:
    st.success("No unresolved or detected conflicts for this workflow run.", title="Clean verification")
    st.stop()

for cf in conflicts:
    with st.container(border=True):
        c_top1, c_top2 = st.columns([3, 1])
        with c_top1:
            st.subheader(f":material/compare_arrows: {cf['metric_key']} — `{cf['conflict_type']}` ({cf['variance_pct']}% variance)")
        with c_top2:
            st.markdown(f"**Status:** {status_badge_markdown(cf['resolution_status'])}")

        st.warning(cf["description"], title="Escalated discrepancy")

        col_a, col_b = st.columns(2)
        with col_a:
            with st.container(border=True):
                st.markdown(f"**Source A:** {cf['source_a_label']}")
                st.metric("Reported value (A)", f"{cf['source_a_value']:,.2f} {cf['source_a_unit']}")
                ev_a = fetch_evidence_chunk(cf["source_a_evidence_id"]) if cf.get("source_a_evidence_id") else None
                if ev_a:
                    st.caption(ev_a["text"])
                    if ev_a["file_type"] == "pdf" and ev_a.get("page_number"):
                        bbox = json.loads(ev_a["bbox_json"]) if ev_a.get("bbox_json") else None
                        png = render_pdf_page_with_highlight(
                            Path(ev_a["file_path"]), int(ev_a["page_number"]), bbox, ev_a["text"]
                        )
                        st.image(png, alt="Source A PDF highlight", width="stretch")

        with col_b:
            with st.container(border=True):
                st.markdown(f"**Source B:** {cf['source_b_label']}")
                st.metric("Reported value (B)", f"{cf['source_b_value']:,.2f} {cf['source_b_unit']}")
                ev_b = fetch_evidence_chunk(cf["source_b_evidence_id"]) if cf.get("source_b_evidence_id") else None
                if ev_b:
                    st.caption(ev_b["text"])
                    if ev_b.get("sheet_name"):
                        st.caption(f"Excel: `{ev_b['sheet_name']}` · Cell `{ev_b.get('cell_ref')}`")

        with st.form(f"resolve_form_{cf['id']}"):
            r1, r2 = st.columns([1, 2])
            with r1:
                reviewer = st.text_input("Reviewer name", value="Lead ESG Auditor", key=f"rev_{cf['id']}")
                decision = st.segmented_control(
                    "Approval decision",
                    options=["APPROVED_SOURCE_A", "APPROVED_SOURCE_B", "REJECTED_CLARIFICATION"],
                    default="APPROVED_SOURCE_B",
                    key=f"dec_{cf['id']}",
                )
            with r2:
                notes = st.text_area(
                    "Assurance rationale / audit note",
                    value="Verified against calibrated utility meter ledger; updated questionnaire record.",
                    key=f"notes_{cf['id']}",
                )
            if st.form_submit_button("Record human approval decision", type="primary", icon=":material/verified_user:"):
                resolve_conflict_and_update(
                    conflict_id=cf["id"],
                    resolution_status=decision or "APPROVED_SOURCE_B",
                    resolved_by=reviewer,
                    resolution_notes=notes,
                )
                st.success(f"Conflict {cf['id']} updated to `{decision}` and logged to audit trail.")
                st.rerun()
