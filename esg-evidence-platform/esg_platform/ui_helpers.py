"""Shared UI helpers and database query functions for the Streamlit dashboard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st

from esg_platform.db.database import db_session, init_db, rows_to_dicts


def ensure_initialized() -> None:
    if "db_ready" not in st.session_state:
        init_db()
        st.session_state["db_ready"] = True
    if "selected_run_id" not in st.session_state:
        st.session_state["selected_run_id"] = get_latest_run_id()
    if "selected_evidence_id" not in st.session_state:
        st.session_state["selected_evidence_id"] = None


def get_latest_run_id() -> str | None:
    with db_session() as conn:
        row = conn.execute("SELECT run_id FROM workflow_runs ORDER BY started_at DESC LIMIT 1").fetchone()
        return row["run_id"] if row else None


def fetch_all_runs() -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM workflow_runs ORDER BY started_at DESC").fetchall())


def fetch_documents() -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM documents ORDER BY uploaded_at DESC").fetchall())


def fetch_agents() -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM agent_registry ORDER BY step_order ASC").fetchall())


def fetch_run_summary(run_id: str | None) -> dict[str, Any]:
    with db_session() as conn:
        agent_count = conn.execute("SELECT COUNT(*) FROM agent_registry").fetchone()[0]
        doc_count = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        if not run_id:
            return {
                "agent_count": agent_count,
                "doc_count": doc_count,
                "question_count": 0,
                "evidence_coverage_pct": None,
                "calc_count": 0,
                "pending_conflicts": 0,
                "run": None,
            }
        run = conn.execute("SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,)).fetchone()
        q_rows = rows_to_dicts(conn.execute("SELECT * FROM questionnaire_items WHERE run_id = ?", (run_id,)).fetchall())
        calc_count = conn.execute("SELECT COUNT(*) FROM calculations WHERE run_id = ?", (run_id,)).fetchone()[0]
        pending_conflicts = conn.execute(
            "SELECT COUNT(*) FROM conflicts WHERE run_id = ? AND resolution_status = 'PENDING_REVIEW'",
            (run_id,),
        ).fetchone()[0]
        with_ev = sum(1 for q in q_rows if q.get("primary_evidence_id"))
        cov = round(with_ev / len(q_rows) * 100.0, 1) if q_rows else None
        return {
            "agent_count": agent_count,
            "doc_count": doc_count,
            "question_count": len(q_rows),
            "evidence_coverage_pct": cov,
            "calc_count": calc_count,
            "pending_conflicts": pending_conflicts,
            "run": dict(run) if run else None,
        }


def fetch_evidence_chunk(evidence_id: str) -> dict[str, Any] | None:
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT ec.*, d.filename, d.file_type, d.file_path
            FROM evidence_chunks ec
            JOIN documents d ON ec.document_id = d.id
            WHERE ec.id = ?
            """,
            (evidence_id,),
        ).fetchone()
        return dict(row) if row else None


def status_badge_markdown(status: str) -> str:
    colors = {
        "ANSWERED": "green",
        "NOT_DISCLOSED": "gray",
        "NOT_APPLICABLE": "blue",
        "NON_COMPLIANT": "red",
        "CONFLICT": "orange",
        "COMPLETED": "green",
        "RECOVERED": "blue",
        "FAILED": "red",
        "RESUMED": "blue",
        "RUNNING": "orange",
        "PENDING_REVIEW": "orange",
        "APPROVED_SOURCE_A": "green",
        "APPROVED_SOURCE_B": "green",
        "REJECTED_CLARIFICATION": "red",
    }
    c = colors.get(status, "gray")
    return f":{c}-badge[{status}]"


def _pyarrow_available() -> bool:
    try:
        import pyarrow.compute  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


def render_data_table(rows: list[dict[str, Any]], columns: list[str] | None = None, alt: str = "Data table") -> None:
    """Render st.dataframe when pyarrow/pandas runtime is available, else native Markdown table."""
    if not rows:
        st.info("No rows to display.")
        return
    cols = columns or list(rows[0].keys())
    clean_rows = [{c: r.get(c, "") for c in cols} for r in rows]
    if _pyarrow_available():
        st.dataframe(clean_rows, hide_index=True, width="stretch", alt=alt)
        return

    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    body_lines = []
    for r in clean_rows:
        vals = [str(r.get(c, "")).replace("|", "\\|").replace("\n", " ")[:120] for c in cols]
        body_lines.append("| " + " | ".join(vals) + " |")
    st.markdown("\n".join([header, sep, *body_lines]))

