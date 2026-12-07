"""FastAPI REST Backend for the ESG Evidence Intelligence & Assurance Platform."""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from esg_platform.agents.workflow import (
    resolve_conflict_and_update,
    resume_esg_workflow,
    run_esg_workflow,
)
from esg_platform.config import DB_PATH, UPLOAD_DIR
from esg_platform.db.database import db_session, init_db, rows_to_dicts
from esg_platform.models.schemas import ConflictResolutionRequest, WorkflowStartRequest
from esg_platform.services.demo_loader import load_demo_dataset, register_document_in_db
from esg_platform.services.document_extractor import (
    parse_questionnaire_file,
    render_pdf_page_with_highlight,
)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="ESG Evidence Intelligence & Assurance Platform API",
    version="1.0.0",
    description="12-Agent LangGraph ESG platform with click-to-verify PDF highlights, deterministic calculations, and conflict-aware verification.",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/agents")
def list_agents() -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM agent_registry ORDER BY step_order ASC").fetchall())


@app.post("/demo/load")
def api_load_demo() -> dict[str, Any]:
    return load_demo_dataset()


@app.get("/documents")
def list_documents() -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM documents ORDER BY uploaded_at DESC").fetchall())


@app.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    source_tier: str = Form("primary"),
    company: str = Form(""),
    reporting_year: str = Form("FY2024-25"),
    facility: str = Form(""),
) -> dict[str, Any]:
    suffix = Path(file.filename or "").suffix.lower().lstrip(".")
    if suffix not in ("pdf", "xlsx", "xlsm", "docx", "csv"):
        raise HTTPException(status_code=400, detail=f"Unsupported file type: .{suffix}")

    dest = UPLOAD_DIR / f"{uuid.uuid4().hex[:8]}_{file.filename}"
    content = await file.read()
    dest.write_bytes(content)

    return register_document_in_db(
        file_path=dest,
        file_type=suffix,
        source_tier=source_tier,
        company=company,
        reporting_year=reporting_year,
        facility=facility,
    )


@app.post("/workflows/run")
def api_run_workflow(req: WorkflowStartRequest) -> dict[str, Any]:
    questions = None
    if req.questionnaire_id:
        with db_session() as conn:
            q_doc = conn.execute("SELECT file_path FROM documents WHERE id = ?", (req.questionnaire_id,)).fetchone()
            if q_doc:
                questions = parse_questionnaire_file(Path(q_doc["file_path"]))
    return run_esg_workflow(
        objective=req.objective,
        framework=req.framework,
        company=req.company,
        reporting_year=req.reporting_year,
        document_ids=req.document_ids or None,
        questions=questions,
        inject_failure_node=req.inject_failure_node,
    )


@app.post("/workflows/{run_id}/resume")
def api_resume_workflow(run_id: str) -> dict[str, Any]:
    try:
        return resume_esg_workflow(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/workflows")
def list_workflows() -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM workflow_runs ORDER BY started_at DESC").fetchall())


@app.get("/workflows/{run_id}/executions")
def get_workflow_executions(run_id: str) -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(
            conn.execute(
                """
                SELECT ae.*, ar.display_name, ar.step_order, ar.execution_mode
                FROM agent_executions ae
                JOIN agent_registry ar ON ae.agent_id = ar.agent_id
                WHERE ae.run_id = ?
                ORDER BY ar.step_order ASC, ae.attempt ASC
                """,
                (run_id,),
            ).fetchall()
        )


@app.get("/workflows/{run_id}/questionnaire")
def get_questionnaire_items(run_id: str) -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(
            conn.execute("SELECT * FROM questionnaire_items WHERE run_id = ? ORDER BY question_code ASC", (run_id,)).fetchall()
        )


@app.get("/workflows/{run_id}/calculations")
def get_calculations(run_id: str) -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(
            conn.execute("SELECT * FROM calculations WHERE run_id = ? ORDER BY scope ASC, metric_key ASC", (run_id,)).fetchall()
        )


@app.get("/factors")
def list_emission_factors() -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM emission_factors ORDER BY scope ASC, factor_key ASC").fetchall())


@app.get("/workflows/{run_id}/conflicts")
def get_conflicts(run_id: str) -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM conflicts WHERE run_id = ?", (run_id,)).fetchall())


@app.post("/conflicts/{conflict_id}/resolve")
def api_resolve_conflict(conflict_id: str, req: ConflictResolutionRequest) -> dict[str, Any]:
    try:
        return resolve_conflict_and_update(
            conflict_id=conflict_id,
            resolution_status=req.resolution_status.value,
            resolved_by=req.resolved_by,
            resolution_notes=req.resolution_notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/evidence/{evidence_id}")
def get_evidence_detail(evidence_id: str) -> dict[str, Any]:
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
        if not row:
            raise HTTPException(status_code=404, detail="Evidence chunk not found")
        return dict(row)


@app.get("/evidence/{evidence_id}/render")
def render_evidence_highlight(evidence_id: str) -> Response:
    ev = get_evidence_detail(evidence_id)
    if ev["file_type"] != "pdf" or not ev.get("page_number"):
        raise HTTPException(status_code=400, detail="PDF rendering is only supported for PDF evidence chunks")
    bbox = json.loads(ev["bbox_json"]) if ev.get("bbox_json") else None
    png_bytes = render_pdf_page_with_highlight(
        file_path=Path(ev["file_path"]),
        page_number=int(ev["page_number"]),
        bbox=bbox,
        highlight_text=ev["text"],
    )
    return Response(content=png_bytes, media_type="image/png")


@app.get("/workflows/{run_id}/audit")
def get_audit_trail(run_id: str) -> list[dict[str, Any]]:
    with db_session() as conn:
        return rows_to_dicts(
            conn.execute("SELECT * FROM audit_logs WHERE run_id = ? ORDER BY created_at DESC", (run_id,)).fetchall()
        )
