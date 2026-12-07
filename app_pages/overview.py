"""Overview & Document Upload page."""

from __future__ import annotations

import uuid
from pathlib import Path

import streamlit as st

from esg_platform.config import UPLOAD_DIR
from esg_platform.services.demo_loader import load_demo_dataset, register_document_in_db
from esg_platform.ui_helpers import fetch_documents, fetch_run_summary, render_data_table

st.title(":material/eco: Documents & Overview")

summary = fetch_run_summary(st.session_state.get("selected_run_id"))

with st.container(horizontal=True):
    st.metric("Registered agents", str(summary["agent_count"]), border=True)
    st.metric("Ingested documents", str(summary["doc_count"]), border=True)
    cov_display = f"{summary['evidence_coverage_pct']}%" if summary["evidence_coverage_pct"] is not None else "—"
    st.metric("Evidence coverage (measured)", cov_display, border=True)
    st.metric("Deterministic calculations", str(summary["calc_count"]), border=True)
    st.metric("Pending conflicts", str(summary["pending_conflicts"]), border=True)

col_demo, col_upload = st.columns([1, 1.3])

with col_demo:
    with st.container(border=True):
        st.subheader(":material/science: One-click realistic BRSR demo dataset")
        st.markdown(
            "Loads four verifiable sample files into your workspace:\n"
            "- **BRSR Report PDF** (`Vardhman_Tech_BRSR_FY2024_25.pdf`) — 3-page report with bounding-box coordinates\n"
            "- **Utility Ledger Excel** (`Chennai_Plant_Utility_Ledger_FY2024_25.xlsx`) — merged headers, `=SUM()` formula, hidden audit sheet, and a **clearly labelled test discrepancy** (`120,000 kWh` vs `100,000 kWh` in the PDF)\n"
            "- **Governance & HR Policy Word** (`Vardhman_Governance_HR_Policy.docx`) — paragraphs & KPI tables\n"
            "- **BRSR / GRI / IFRS S2 Questionnaire CSV** (`BRSR_GRI_Questionnaire_Sample.csv`)"
        )
        if st.button("Load BRSR demo dataset", type="primary", icon=":material/download_done:", width="stretch"):
            res = load_demo_dataset()
            st.success(f"Loaded {len(res['documents'])} demo documents.", title="Demo dataset ready")
            st.rerun()

with col_upload:
    with st.container(border=True):
        st.subheader(":material/upload_file: Upload corporate ESG documents")
        with st.form("doc_upload_form", clear_on_submit=True):
            uploaded_files = st.file_uploader(
                "Choose PDF, Excel (.xlsx), Word (.docx), or Questionnaire (.csv/.xlsx)",
                type=["pdf", "xlsx", "xlsm", "docx", "csv"],
                accept_multiple_files=True,
            )
            c1, c2 = st.columns(2)
            with c1:
                company = st.text_input("Company name", value="Vardhman Precision Tech Ltd")
                reporting_year = st.text_input("Reporting year", value="FY2024-25")
            with c2:
                facility = st.text_input("Primary facility", value="Chennai Plant")
                source_tier = st.segmented_control(
                    "Evidence tier",
                    options=["primary", "secondary"],
                    default="primary",
                )
            submitted = st.form_submit_button("Save uploaded documents", icon=":material/save:", width="stretch")
            if submitted and uploaded_files:
                saved_count = 0
                for uf in uploaded_files:
                    suffix = Path(uf.name).suffix.lower().lstrip(".")
                    dest = UPLOAD_DIR / f"{uuid.uuid4().hex[:8]}_{uf.name}"
                    dest.write_bytes(uf.getbuffer())
                    register_document_in_db(
                        file_path=dest,
                        file_type=suffix,
                        source_tier=source_tier or "primary",
                        company=company,
                        reporting_year=reporting_year,
                        facility=facility,
                    )
                    saved_count += 1
                st.success(f"Registered {saved_count} document(s) in SQLite repository.")
                st.rerun()

with st.container(border=True):
    st.subheader(":material/folder_open: Document repository")
    docs = fetch_documents()
    if docs:
        cols = ["filename", "file_type", "source_tier", "company", "reporting_year", "facility", "page_count", "status", "sha256_hash"]
        render_data_table(docs, columns=cols, alt="Uploaded ESG document repository")
    else:
        st.info("No documents uploaded yet. Load the BRSR demo dataset above or upload your own files.")
