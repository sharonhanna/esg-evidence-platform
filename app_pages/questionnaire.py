"""ESG Questionnaire & Click-to-Verify PDF Highlighting page."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from esg_platform.config import EXPORTS_DIR
from esg_platform.db.database import db_session, rows_to_dicts
from esg_platform.services.document_extractor import render_pdf_page_with_highlight
from esg_platform.ui_helpers import fetch_evidence_chunk, status_badge_markdown

st.title(":material/fact_check: ESG questionnaire & click-to-verify evidence")
st.caption("Inspect every typed status, compliance rationale, calculation lineage, and click to highlight the exact PDF bounding box.")

run_id = st.session_state.get("selected_run_id")
if not run_id:
    st.info("Run the 12-agent workflow first to populate the ESG questionnaire.")
    st.stop()

with db_session() as conn:
    items = rows_to_dicts(
        conn.execute("SELECT * FROM questionnaire_items WHERE run_id = ? ORDER BY question_code ASC", (run_id,)).fetchall()
    )

if not items:
    st.warning("No questionnaire items generated for this run yet (check if the run failed before the Compliance node).")
    st.stop()

status_counts: dict[str, int] = {}
pillars_set: set[str] = set()
for item in items:
    status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1
    pillars_set.add(item["pillar"])

with st.container(horizontal=True):
    for st_name in ("ANSWERED", "CONFLICT", "NOT_DISCLOSED", "NOT_APPLICABLE", "NON_COMPLIANT"):
        st.metric(st_name, str(status_counts.get(st_name, 0)), border=True)

# Filters
col_f1, col_f2 = st.columns(2)
with col_f1:
    selected_statuses = st.pills(
        "Filter by compliance status",
        options=["ANSWERED", "CONFLICT", "NOT_DISCLOSED", "NOT_APPLICABLE", "NON_COMPLIANT"],
        selection_mode="multi",
        default=["ANSWERED", "CONFLICT", "NOT_DISCLOSED", "NOT_APPLICABLE", "NON_COMPLIANT"],
    )
with col_f2:
    pillar_opts = sorted(pillars_set)
    selected_pillars = st.pills(
        "Filter by ESG pillar",
        options=pillar_opts,
        selection_mode="multi",
        default=pillar_opts,
    )

filtered = [
    q for q in items
    if (not selected_statuses or q["status"] in selected_statuses)
    and (not selected_pillars or q["pillar"] in selected_pillars)
]

col_list, col_verify = st.columns([1.15, 1.0])

with col_list:
    with st.container(border=True):
        st.subheader(f":material/list_alt: Questionnaire items ({len(filtered)})")
        if not filtered:
            st.info("No questions match the current filters.")
        else:
            q_labels = {
                q["question_code"]: f"[{q['status']}] {q['question_code']} — {q['question_text'][:85]}"
                for q in filtered
            }
            chosen_code = st.selectbox(
                "Select a disclosure question to inspect & verify",
                options=[q["question_code"] for q in filtered],
                format_func=lambda c: q_labels[c],
            )
            chosen_q = next(q for q in filtered if q["question_code"] == chosen_code)

            st.markdown(f"**Status:** {status_badge_markdown(chosen_q['status'])} · **Framework:** `{chosen_q['framework']}` · **Pillar:** `{chosen_q['pillar']}`")
            st.markdown(f"**Question:** {chosen_q['question_text']}")
            st.info(chosen_q.get("answer_text") or "No answer disclosed in uploaded sources.", title="Generated answer")
            st.caption(f"**Compliance rationale:** {chosen_q['compliance_reason']}")
            st.caption(f"**Confidence:** {chosen_q.get('confidence', 0.0):.2f} · **Metric Key:** `{chosen_q.get('expected_metric_key') or 'unmapped'}`")

            supporting = json.loads(chosen_q.get("supporting_evidence_ids_json") or "[]")
            ev_ids = []
            if chosen_q.get("primary_evidence_id"):
                ev_ids.append(chosen_q["primary_evidence_id"])
            for eid in supporting:
                if eid not in ev_ids:
                    ev_ids.append(eid)

            if ev_ids:
                chosen_ev_id = st.radio(
                    "Click citation to verify source evidence",
                    options=ev_ids,
                    format_func=lambda eid: f"{'Primary' if eid == chosen_q.get('primary_evidence_id') else 'Supporting'} Evidence ({eid})",
                    key="citation_picker",
                )
            else:
                chosen_ev_id = None
                st.warning("No source citation attached (missing disclosure or not applicable).")

            # Export downloads
            md_file = EXPORTS_DIR / f"esg_assurance_report_{run_id}.md"
            csv_file = EXPORTS_DIR / f"esg_questionnaire_{run_id}.csv"
            if md_file.exists() or csv_file.exists():
                st.divider()
                d1, d2 = st.columns(2)
                with d1:
                    if md_file.exists():
                        st.download_button(
                            "Download Assurance Report (.md)",
                            data=md_file.read_bytes(),
                            file_name=md_file.name,
                            mime="text/markdown",
                            width="stretch",
                        )
                with d2:
                    if csv_file.exists():
                        st.download_button(
                            "Download Questionnaire (.csv)",
                            data=csv_file.read_bytes(),
                            file_name=csv_file.name,
                            mime="text/csv",
                            width="stretch",
                        )

with col_verify:
    with st.container(border=True):
        st.subheader(":material/document_scanner: Click-to-verify evidence viewer")
        if filtered and chosen_ev_id:
            ev = fetch_evidence_chunk(chosen_ev_id)
            if ev:
                st.markdown(f"**Source Document:** `{ev['filename']}` (`{ev['file_type'].upper()}`, Tier: `{ev['source_tier']}`)")
                st.code(ev["text"], language=None)
                if ev["file_type"] == "pdf" and ev.get("page_number"):
                    bbox = json.loads(ev["bbox_json"]) if ev.get("bbox_json") else None
                    st.caption(f"Page {ev['page_number']} · Bounding Box (PDF pts): `{bbox}`")
                    png_bytes = render_pdf_page_with_highlight(
                        file_path=Path(ev["file_path"]),
                        page_number=int(ev["page_number"]),
                        bbox=bbox,
                        highlight_text=ev["text"],
                    )
                    st.image(
                        png_bytes,
                        caption=f"Highlighted evidence on Page {ev['page_number']} of {ev['filename']}",
                        alt=f"PDF page {ev['page_number']} highlighting {ev['text'][:60]}",
                        width="stretch",
                    )
                elif ev.get("sheet_name"):
                    hidden_badge = " (HIDDEN SHEET)" if ev.get("is_hidden_sheet") else ""
                    st.caption(
                        f"Excel Sheet: `{ev['sheet_name']}{hidden_badge}` · Cell Ref: `{ev.get('cell_ref')}`"
                    )
                    if ev.get("formula_text"):
                        st.caption(f"Excel Formula Detected: `{ev['formula_text']}`")
                elif ev.get("paragraph_index"):
                    para_ref = ev.get("cell_ref") or f"Paragraph {ev['paragraph_index']}"
                    st.caption(f"Word Location: `{para_ref}`")
            else:
                st.warning("Evidence record not found.")
        else:
            st.info("Select a question with an evidence citation on the left to inspect and highlight its exact source.")
