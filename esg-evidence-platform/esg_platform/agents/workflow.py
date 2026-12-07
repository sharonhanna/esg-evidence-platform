"""12-Agent LangGraph ESG Workflow with SQLite Checkpointing, Failure Injection, and Resume."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph

from esg_platform.config import CHECKPOINT_DB_PATH, DB_PATH
from esg_platform.db.database import db_session, log_audit, rows_to_dicts
from esg_platform.services.calculation_engine import run_deterministic_calculations
from esg_platform.services.compliance_engine import evaluate_compliance
from esg_platform.services.default_questionnaire import DEFAULT_BRSR_QUESTIONS
from esg_platform.services.document_extractor import (
    extract_docx_chunks,
    extract_excel_chunks,
    extract_pdf_chunks,
    utc_now_iso,
)
from esg_platform.services.mapping_engine import map_questions_to_evidence
from esg_platform.services.metric_extractor import extract_metrics_from_chunks
from esg_platform.services.rag_engine import HybridRAGEngine
from esg_platform.services.report_generator import generate_assurance_outputs
from esg_platform.services.verification_engine import detect_conflicts
from esg_platform.services.web_research import discover_external_sources, scrape_permitted_urls


class SimulatedAgentFailure(RuntimeError):
    """Controlled failure raised to demonstrate LangGraph checkpoint & recovery."""

    def __init__(self, agent_id: str, message: str) -> None:
        self.agent_id = agent_id
        super().__init__(message)


class ESGWorkflowState(TypedDict, total=False):
    run_id: str
    objective: str
    framework: str
    company: str
    reporting_year: str
    document_ids: list[str]
    questions: list[dict[str, Any]]
    inject_failure_node: str
    db_path: str
    resumed_from_failure: bool
    plan: dict[str, Any]
    research_notes: dict[str, Any]
    web_search_result: dict[str, Any]
    web_scrape_result: dict[str, Any]
    chunks: list[dict[str, Any]]
    metrics: list[dict[str, Any]]
    rag_stats: dict[str, Any]
    mapped_questions: list[dict[str, Any]]
    mapping_methods: dict[str, int]
    conflicts: list[dict[str, Any]]
    calculations: list[dict[str, Any]]
    calc_summary: dict[str, Any]
    evaluated_questions: list[dict[str, Any]]
    status_counts: dict[str, int]
    report_outputs: dict[str, Any]
    completed_agents: list[str]


def _execute_node(
    state: ESGWorkflowState,
    agent_id: str,
    input_summary: dict[str, Any],
    fn,
) -> dict[str, Any]:
    """Run an agent node with timing, optional failure injection, DB execution logging, and audit log."""
    run_id = state["run_id"]
    db_path = state.get("db_path") or str(DB_PATH)
    started_at = utc_now_iso()
    t0 = time.perf_counter()
    exec_id = f"exec_{uuid.uuid4().hex[:12]}"

    with db_session(db_path) as conn:
        prior = conn.execute(
            "SELECT COUNT(*) AS cnt FROM agent_executions WHERE run_id = ? AND agent_id = ?",
            (run_id, agent_id),
        ).fetchone()
        attempt = int(prior["cnt"]) + 1 if prior else 1
        conn.execute(
            "UPDATE workflow_runs SET current_node = ? WHERE run_id = ?",
            (agent_id, run_id),
        )
        conn.execute(
            """
            INSERT INTO agent_executions (
                id, run_id, agent_id, status, attempt, input_summary_json, started_at
            ) VALUES (?, ?, ?, 'RUNNING', ?, ?, ?)
            """,
            (exec_id, run_id, agent_id, attempt, json.dumps(input_summary, default=str), started_at),
        )

    if state.get("inject_failure_node") == agent_id:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        err_msg = (
            f"Simulated controlled failure injected at '{agent_id}' node (attempt {attempt}). "
            "LangGraph SQLite checkpoint preserved upstream state for resume."
        )
        with db_session(db_path) as conn:
            conn.execute(
                """
                UPDATE agent_executions
                SET status = 'FAILED', latency_ms = ?, error_message = ?, finished_at = ?
                WHERE id = ?
                """,
                (latency_ms, err_msg, utc_now_iso(), exec_id),
            )
            conn.execute(
                """
                UPDATE workflow_runs
                SET status = 'FAILED', failed_node = ?, error_message = ?
                WHERE run_id = ?
                """,
                (agent_id, err_msg, run_id),
            )
            log_audit(
                conn,
                f"aud_{uuid.uuid4().hex[:12]}",
                run_id,
                f"agent:{agent_id}",
                "AGENT_FAILED",
                "agent_execution",
                exec_id,
                {"error": err_msg, "attempt": attempt},
                utc_now_iso(),
            )
        raise SimulatedAgentFailure(agent_id, err_msg)

    try:
        patch, out_summary, tokens_in, tokens_out, cost_usd = fn()
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        final_status = "RECOVERED" if attempt > 1 else "COMPLETED"
        with db_session(db_path) as conn:
            conn.execute(
                """
                UPDATE agent_executions
                SET status = ?, latency_ms = ?, tokens_input = ?, tokens_output = ?,
                    estimated_cost_usd = ?, output_summary_json = ?, finished_at = ?
                WHERE id = ?
                """,
                (
                    final_status,
                    latency_ms,
                    tokens_in,
                    tokens_out,
                    cost_usd,
                    json.dumps(out_summary, default=str),
                    utc_now_iso(),
                    exec_id,
                ),
            )
            log_audit(
                conn,
                f"aud_{uuid.uuid4().hex[:12]}",
                run_id,
                f"agent:{agent_id}",
                f"AGENT_{final_status}",
                "agent_execution",
                exec_id,
                {"latency_ms": latency_ms, "output_summary": out_summary},
                utc_now_iso(),
            )
        completed = list(state.get("completed_agents", []))
        if agent_id not in completed:
            completed.append(agent_id)
        patch["completed_agents"] = completed
        return patch
    except Exception as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        with db_session(db_path) as conn:
            conn.execute(
                """
                UPDATE agent_executions
                SET status = 'FAILED', latency_ms = ?, error_message = ?, finished_at = ?
                WHERE id = ?
                """,
                (latency_ms, str(exc), utc_now_iso(), exec_id),
            )
            conn.execute(
                """
                UPDATE workflow_runs
                SET status = 'FAILED', failed_node = ?, error_message = ?
                WHERE run_id = ?
                """,
                (agent_id, str(exc), run_id),
            )
        raise


def node_orchestrator(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        patch = {}
        out = {
            "run_id": state["run_id"],
            "framework": state["framework"],
            "document_count": len(state.get("document_ids", [])),
            "question_count": len(state.get("questions", [])),
        }
        return patch, out, 0, 0, 0.0

    return _execute_node(state, "orchestrator", {"objective": state["objective"]}, _run)


def node_planner(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        plan = {
            "framework": state["framework"],
            "target_scopes": ["Scope 1", "Scope 2 (Location & Market)", "Scope 3 (Selected)"],
            "requires_web_research": False,
            "tasks": [
                {"step": 1, "task": "Extract multi-format evidence with exact source coordinates"},
                {"step": 2, "task": "Index chunks in hybrid BM25+TF-IDF retriever and suppress duplicates"},
                {"step": 3, "task": "Map questionnaire items dynamically without fixed templates"},
                {"step": 4, "task": "Detect cross-source conflicts and escalate without silent override"},
                {"step": 5, "task": "Execute deterministic GHG calculations with versioned factors"},
                {"step": 6, "task": "Assign 5 typed compliance statuses and render assurance exports"},
            ],
        }
        return {"plan": plan}, {"task_count": len(plan["tasks"])}, 0, 0, 0.0

    return _execute_node(state, "planner", {"framework": state["framework"]}, _run)


def node_research(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        fw = state["framework"]
        # Static framework knowledge base (deterministic baseline)
        notes = {
            "required_disclosures": [
                "BRSR Principle 6 Energy & GHG Scope 1/2/3",
                "BRSR Principle 6 Water & Waste Circularity",
                "BRSR Principle 3 Workforce Diversity & LTIFR Safety",
                "BRSR Principle 1/9 Governance & Data Privacy",
            ],
            "regulatory_references": [
                "SEBI BRSR Core Annexure I",
                "GHG Protocol Corporate & Scope 2 Guidance",
                "CEA CO2 Baseline Database v20.0",
                "UK DESNZ / DEFRA 2024 Conversion Factors",
            ],
            "gap_hypotheses": [],
            "mode": "deterministic_fallback",
        }
        # Real LLM step (optional): derive gap hypotheses from the actual uploaded document inventory.
        from esg_platform.services.llm_client import complete_json

        inventory: list[dict[str, Any]] = []
        ids = state.get("document_ids") or []
        if ids:
            marks = ",".join("?" for _ in ids)
            with db_session(state["db_path"]) as conn:
                inventory = rows_to_dicts(
                    conn.execute(f"SELECT filename, file_type, source_tier FROM documents WHERE id IN ({marks})", ids).fetchall()
                )
        prompt = (
            f"You are an ESG analyst preparing a {fw} questionnaire. Objective: {state['objective']}. "
            f"Uploaded documents: {json.dumps(inventory)[:2000]}. "
            'Return ONLY JSON: {"gap_hypotheses": [up to 4 short strings on likely disclosure gaps or cross-source '
            'inconsistencies to verify]}'
        )
        res = complete_json(prompt)
        tin = tout = 0
        cost = 0.0
        if res and isinstance(res.data.get("gap_hypotheses"), list):
            notes["gap_hypotheses"] = [str(x) for x in res.data["gap_hypotheses"]][:4]
            notes["mode"] = f"llm:{res.provider}/{res.model}"
            tin, tout, cost = res.tokens_in, res.tokens_out, res.cost_usd
        else:
            notes["gap_hypotheses"] = [
                "Check for missing Scope 3 categories or undisclosed governance fines",
                "Verify facility-level electricity across BRSR PDF vs utility spreadsheets",
            ]
        summary = {"disclosures_identified": len(notes["required_disclosures"]), "mode": notes["mode"]}
        return {"research_notes": notes}, summary, tin, tout, cost

    return _execute_node(state, "research", {"framework": state["framework"]}, _run)


def node_web_search(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        res = discover_external_sources([f"{state['framework']} emission factors India CEA"])
        return {"web_search_result": res}, {"status": res["status"], "urls": len(res["urls_discovered"])}, 0, 0, 0.0

    return _execute_node(state, "web_search", {"framework": state["framework"]}, _run)


def node_web_scraping(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        urls = [u["url"] for u in state.get("web_search_result", {}).get("urls_discovered", [])]
        res = scrape_permitted_urls(urls)
        return {"web_scrape_result": res}, {"status": res["status"], "scraped": len(res["scraped_records"])}, 0, 0, 0.0

    return _execute_node(state, "web_scraping", {"url_count": len(state.get("web_search_result", {}).get("urls_discovered", []))}, _run)


def node_document_extraction(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        db_path = state.get("db_path") or str(DB_PATH)
        doc_ids = state.get("document_ids", [])
        all_chunks: list[dict[str, Any]] = []
        seen_hashes: dict[str, str] = {}
        duplicates = 0

        with db_session(db_path) as conn:
            if doc_ids:
                placeholders = ",".join("?" for _ in doc_ids)
                docs = rows_to_dicts(
                    conn.execute(f"SELECT * FROM documents WHERE id IN ({placeholders})", doc_ids).fetchall()
                )
            else:
                docs = rows_to_dicts(conn.execute("SELECT * FROM documents").fetchall())

            # Load existing hashes from earlier chunks of other docs if incremental
            for d in docs:
                conn.execute("DELETE FROM extracted_metrics WHERE document_id = ?", (d["id"],))
                conn.execute("DELETE FROM evidence_chunks WHERE document_id = ?", (d["id"],))

                p = Path(d["file_path"])
                ftype = d["file_type"].lower()
                if ftype == "pdf":
                    chunks, page_count = extract_pdf_chunks(
                        p, d["id"], d["source_tier"], d.get("company", ""), d.get("reporting_year", "")
                    )
                elif ftype in ("xlsx", "xlsm"):
                    chunks, page_count = extract_excel_chunks(
                        p, d["id"], d["source_tier"], d.get("company", ""), d.get("reporting_year", "")
                    )
                elif ftype == "docx":
                    chunks, page_count = extract_docx_chunks(
                        p, d["id"], d["source_tier"], d.get("company", ""), d.get("reporting_year", "")
                    )
                else:
                    chunks, page_count = [], 0

                for c in chunks:
                    h = c["normalized_hash"]
                    if h in seen_hashes:
                        c["is_duplicate"] = 1
                        c["duplicate_of_id"] = seen_hashes[h]
                        duplicates += 1
                    else:
                        c["is_duplicate"] = 0
                        c["duplicate_of_id"] = None
                        seen_hashes[h] = c["id"]

                    conn.execute(
                        """
                        INSERT INTO evidence_chunks (
                            id, document_id, chunk_index, text, normalized_hash, is_duplicate, duplicate_of_id,
                            page_number, bbox_json, page_width, page_height, sheet_name, cell_ref,
                            is_hidden_sheet, formula_text, paragraph_index, source_url, retrieved_at,
                            source_tier, company, reporting_year, facility, created_at
                        ) VALUES (
                            :id, :document_id, :chunk_index, :text, :normalized_hash, :is_duplicate, :duplicate_of_id,
                            :page_number, :bbox_json, :page_width, :page_height, :sheet_name, :cell_ref,
                            :is_hidden_sheet, :formula_text, :paragraph_index, :source_url, :retrieved_at,
                            :source_tier, :company, :reporting_year, :facility, :created_at
                        )
                        """,
                        c,
                    )
                    all_chunks.append(c)

                conn.execute(
                    "UPDATE documents SET page_count = ?, status = 'extracted' WHERE id = ?",
                    (page_count, d["id"]),
                )

            metrics = extract_metrics_from_chunks(
                all_chunks,
                default_company=state.get("company", ""),
                default_year=state.get("reporting_year", "FY2024-25"),
            )
            for m in metrics:
                conn.execute(
                    """
                    INSERT INTO extracted_metrics (
                        id, document_id, evidence_id, metric_key, metric_label, raw_value,
                        numeric_value, unit, reporting_year, company, facility, boundary,
                        data_quality, confidence, extraction_method, created_at
                    ) VALUES (
                        :id, :document_id, :evidence_id, :metric_key, :metric_label, :raw_value,
                        :numeric_value, :unit, :reporting_year, :company, :facility, :boundary,
                        :data_quality, :confidence, :extraction_method, :created_at
                    )
                    """,
                    m,
                )

        return (
            {"chunks": all_chunks, "metrics": metrics},
            {
                "documents_processed": len(docs),
                "chunks_extracted": len(all_chunks),
                "metrics_extracted": len(metrics),
                "duplicates_detected": duplicates,
            },
            0,
            0,
            0.0,
        )

    return _execute_node(state, "document_extraction", {"document_ids": state.get("document_ids", [])}, _run)


def node_rag(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        chunks = state.get("chunks", [])
        rag = HybridRAGEngine(chunks)
        questions = state.get("questions") or DEFAULT_BRSR_QUESTIONS
        primary_hits = 0
        secondary_hits = 0
        for q in questions[:10]:
            hits = rag.retrieve(
                q["question_text"],
                top_k=3,
                company_filter=state.get("company", ""),
                year_filter=state.get("reporting_year", ""),
            )
            for h in hits:
                if h.get("source_tier", "primary") == "primary":
                    primary_hits += 1
                else:
                    secondary_hits += 1
        stats = {
            "indexed_unique_chunks": len(rag.unique_chunks),
            "duplicates_filtered": rag.duplicates_filtered,
            "primary_hits": primary_hits,
            "secondary_hits": secondary_hits,
        }
        return {"rag_stats": stats}, stats, 0, 0, 0.0

    return _execute_node(state, "rag", {"chunk_count": len(state.get("chunks", []))}, _run)


def node_esg_mapping(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        questions = state.get("questions") or DEFAULT_BRSR_QUESTIONS
        mapped, methods = map_questions_to_evidence(
            questions=questions,
            metrics=state.get("metrics", []),
            chunks=state.get("chunks", []),
            company=state.get("company", ""),
            reporting_year=state.get("reporting_year", ""),
        )
        return (
            {"mapped_questions": mapped, "mapping_methods": methods},
            {"question_count": len(mapped), "mapping_methods": methods},
            0,
            0,
            0.0,
        )

    return _execute_node(state, "esg_mapping", {"question_count": len(state.get("questions") or DEFAULT_BRSR_QUESTIONS)}, _run)


def node_verification(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        db_path = state.get("db_path") or str(DB_PATH)
        run_id = state["run_id"]
        metrics = state.get("metrics", [])
        mapped_q = state.get("mapped_questions", [])
        with db_session(db_path) as conn:
            docs = rows_to_dicts(conn.execute("SELECT * FROM documents").fetchall())
            docs_by_id = {d["id"]: d for d in docs}
            conflicts = detect_conflicts(metrics, docs_by_id, run_id=run_id)

            # Attach matching question_code when available
            q_by_metric = {q.get("expected_metric_key"): q["question_code"] for q in mapped_q if q.get("expected_metric_key")}
            conn.execute("DELETE FROM conflicts WHERE run_id = ?", (run_id,))
            for cf in conflicts:
                if not cf["question_code"] and cf["metric_key"] in q_by_metric:
                    cf["question_code"] = q_by_metric[cf["metric_key"]]
                conn.execute(
                    """
                    INSERT INTO conflicts (
                        id, run_id, metric_key, question_code, conflict_type, facility, reporting_year,
                        source_a_metric_id, source_a_evidence_id, source_a_label, source_a_value, source_a_unit,
                        source_b_metric_id, source_b_evidence_id, source_b_label, source_b_value, source_b_unit,
                        variance_pct, description, resolution_status, resolved_by, resolution_notes, resolved_at
                    ) VALUES (
                        :id, :run_id, :metric_key, :question_code, :conflict_type, :facility, :reporting_year,
                        :source_a_metric_id, :source_a_evidence_id, :source_a_label, :source_a_value, :source_a_unit,
                        :source_b_metric_id, :source_b_evidence_id, :source_b_label, :source_b_value, :source_b_unit,
                        :variance_pct, :description, :resolution_status, :resolved_by, :resolution_notes, :resolved_at
                    )
                    """,
                    cf,
                )

        out = {
            "conflicts_detected": len(conflicts),
            "escalations_created": len(conflicts),
        }
        return {"conflicts": conflicts}, out, 0, 0, 0.0

    return _execute_node(state, "verification", {"metric_count": len(state.get("metrics", []))}, _run)


def node_calculation(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        db_path = state.get("db_path") or str(DB_PATH)
        run_id = state["run_id"]
        conflicting_keys = {c["metric_key"] for c in state.get("conflicts", []) if c["resolution_status"] == "PENDING_REVIEW"}
        with db_session(db_path) as conn:
            factors = rows_to_dicts(conn.execute("SELECT * FROM emission_factors").fetchall())
            calcs, summary = run_deterministic_calculations(
                metrics=state.get("metrics", []),
                factors=factors,
                run_id=run_id,
                conflicting_metric_keys=conflicting_keys,
            )
            conn.execute("DELETE FROM calculations WHERE run_id = ?", (run_id,))
            for c in calcs:
                conn.execute(
                    """
                    INSERT INTO calculations (
                        id, run_id, scope, method, metric_key, facility, reporting_year,
                        activity_value, activity_unit, converted_value, converted_unit,
                        factor_id, factor_value, factor_unit, factor_source, factor_version,
                        emissions_kg_co2e, emissions_t_co2e, formula, source_metric_id,
                        source_evidence_id, status, created_at
                    ) VALUES (
                        :id, :run_id, :scope, :method, :metric_key, :facility, :reporting_year,
                        :activity_value, :activity_unit, :converted_value, :converted_unit,
                        :factor_id, :factor_value, :factor_unit, :factor_source, :factor_version,
                        :emissions_kg_co2e, :emissions_t_co2e, :formula, :source_metric_id,
                        :source_evidence_id, :status, :created_at
                    )
                    """,
                    c,
                )
        return {"calculations": calcs, "calc_summary": summary}, summary, 0, 0, 0.0

    return _execute_node(state, "calculation", {"metric_count": len(state.get("metrics", []))}, _run)


def node_compliance(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        db_path = state.get("db_path") or str(DB_PATH)
        run_id = state["run_id"]
        evaluated, status_counts = evaluate_compliance(
            mapped_questions=state.get("mapped_questions", []),
            calculations=state.get("calculations", []),
            conflicts=state.get("conflicts", []),
            framework=state.get("framework", "BRSR"),
        )
        now = utc_now_iso()
        with db_session(db_path) as conn:
            conn.execute("DELETE FROM questionnaire_items WHERE run_id = ?", (run_id,))
            for q in evaluated:
                lineage = {
                    "run_id": run_id,
                    "metric_key": q.get("expected_metric_key", ""),
                    "primary_evidence_id": q.get("primary_evidence_id"),
                    "calculation_id": q.get("calculation_id"),
                    "conflict_id": q.get("conflict_id"),
                }
                conn.execute(
                    """
                    INSERT INTO questionnaire_items (
                        id, run_id, question_code, framework, pillar, question_text,
                        expected_metric_key, applicability_rule, materiality, answer_text,
                        numeric_answer, answer_unit, status, compliance_reason, confidence,
                        primary_evidence_id, supporting_evidence_ids_json, calculation_id,
                        conflict_id, lineage_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"qi_{uuid.uuid4().hex[:12]}",
                        run_id,
                        q["question_code"],
                        q["framework"],
                        q["pillar"],
                        q["question_text"],
                        q.get("expected_metric_key", ""),
                        q.get("applicability_rule", "always"),
                        q.get("materiality", "material"),
                        q.get("answer_text", ""),
                        q.get("numeric_answer"),
                        q.get("answer_unit", ""),
                        q["status"],
                        q["compliance_reason"],
                        q.get("confidence", 0.0),
                        q.get("primary_evidence_id"),
                        json.dumps(q.get("supporting_evidence_ids", [])),
                        q.get("calculation_id"),
                        q.get("conflict_id"),
                        json.dumps(lineage),
                        now,
                    ),
                )
        return {"evaluated_questions": evaluated, "status_counts": status_counts}, status_counts, 0, 0, 0.0

    return _execute_node(state, "compliance", {"mapped_count": len(state.get("mapped_questions", []))}, _run)


def node_report_generation(state: ESGWorkflowState) -> dict[str, Any]:
    def _run():
        db_path = state.get("db_path") or str(DB_PATH)
        run_id = state["run_id"]
        with db_session(db_path) as conn:
            execs = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM agent_executions WHERE run_id = ? ORDER BY started_at ASC", (run_id,)
                ).fetchall()
            )
            outputs = generate_assurance_outputs(
                run_id=run_id,
                framework=state.get("framework", "BRSR"),
                company=state.get("company", ""),
                reporting_year=state.get("reporting_year", ""),
                questions=state.get("evaluated_questions", []),
                calculations=state.get("calculations", []),
                conflicts=state.get("conflicts", []),
                agent_executions=execs,
            )
            final_run_status = "RESUMED" if state.get("resumed_from_failure") else "COMPLETED"
            conn.execute(
                """
                UPDATE workflow_runs
                SET status = ?, current_node = 'report_generation', completed_at = ?
                WHERE run_id = ?
                """,
                (final_run_status, utc_now_iso(), run_id),
            )
        return {"report_outputs": outputs}, outputs, 0, 0, 0.0

    return _execute_node(state, "report_generation", {"run_id": state["run_id"]}, _run)


def build_esg_graph(checkpointer: SqliteSaver):
    builder = StateGraph(ESGWorkflowState)
    builder.add_node("orchestrator", node_orchestrator)
    builder.add_node("planner", node_planner)
    builder.add_node("research", node_research)
    builder.add_node("web_search", node_web_search)
    builder.add_node("web_scraping", node_web_scraping)
    builder.add_node("document_extraction", node_document_extraction)
    builder.add_node("rag", node_rag)
    builder.add_node("esg_mapping", node_esg_mapping)
    builder.add_node("verification", node_verification)
    builder.add_node("calculation", node_calculation)
    builder.add_node("compliance", node_compliance)
    builder.add_node("report_generation", node_report_generation)

    builder.set_entry_point("orchestrator")
    builder.add_edge("orchestrator", "planner")
    builder.add_edge("planner", "research")
    builder.add_edge("research", "web_search")
    builder.add_edge("web_search", "web_scraping")
    builder.add_edge("web_scraping", "document_extraction")
    builder.add_edge("document_extraction", "rag")
    builder.add_edge("rag", "esg_mapping")
    builder.add_edge("esg_mapping", "verification")
    builder.add_edge("verification", "calculation")
    builder.add_edge("calculation", "compliance")
    builder.add_edge("compliance", "report_generation")
    builder.add_edge("report_generation", END)

    return builder.compile(checkpointer=checkpointer)


def run_esg_workflow(
    objective: str,
    framework: str = "BRSR",
    company: str = "",
    reporting_year: str = "FY2024-25",
    document_ids: list[str] | None = None,
    questions: list[dict[str, Any]] | None = None,
    inject_failure_node: str = "",
    db_path: Path | str | None = None,
    checkpoint_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Execute the 12-agent ESG LangGraph workflow with persistent SQLite checkpointing."""
    target_db = str(db_path or DB_PATH)
    target_ckpt = str(checkpoint_db_path or CHECKPOINT_DB_PATH)
    run_id = f"run_{uuid.uuid4().hex[:10]}"
    thread_id = f"thread_{run_id}"
    now = utc_now_iso()

    with db_session(target_db) as conn:
        if not document_ids:
            docs = rows_to_dicts(conn.execute("SELECT id FROM documents").fetchall())
            doc_ids = [d["id"] for d in docs]
        else:
            doc_ids = list(document_ids)
        conn.execute(
            """
            INSERT INTO workflow_runs (
                run_id, objective, framework, company, reporting_year, status,
                current_node, inject_failure_node, checkpoint_thread_id, started_at
            ) VALUES (?, ?, ?, ?, ?, 'RUNNING', 'orchestrator', ?, ?, ?)
            """,
            (run_id, objective, framework, company, reporting_year, inject_failure_node, thread_id, now),
        )
        log_audit(
            conn,
            f"aud_{uuid.uuid4().hex[:12]}",
            run_id,
            "system:api",
            "WORKFLOW_STARTED",
            "workflow_run",
            run_id,
            {"framework": framework, "inject_failure_node": inject_failure_node, "documents": doc_ids},
            now,
        )

    initial_state: ESGWorkflowState = {
        "run_id": run_id,
        "objective": objective,
        "framework": framework,
        "company": company,
        "reporting_year": reporting_year,
        "document_ids": doc_ids,
        "questions": questions or DEFAULT_BRSR_QUESTIONS,
        "inject_failure_node": inject_failure_node,
        "db_path": target_db,
        "resumed_from_failure": False,
        "completed_agents": [],
    }

    ckpt_conn = sqlite3.connect(target_ckpt, check_same_thread=False)
    try:
        saver = SqliteSaver(ckpt_conn)
        graph = build_esg_graph(saver)
        config = {"configurable": {"thread_id": thread_id}}
        try:
            final_state = graph.invoke(initial_state, config=config)
            return {
                "run_id": run_id,
                "status": "COMPLETED",
                "thread_id": thread_id,
                "completed_agents": final_state.get("completed_agents", []),
                "status_counts": final_state.get("status_counts", {}),
                "calc_summary": final_state.get("calc_summary", {}),
                "report_outputs": final_state.get("report_outputs", {}),
            }
        except SimulatedAgentFailure as exc:
            return {
                "run_id": run_id,
                "status": "FAILED",
                "failed_node": exc.agent_id,
                "error_message": str(exc),
                "thread_id": thread_id,
                "can_resume": True,
            }
    finally:
        ckpt_conn.close()


def resume_esg_workflow(
    run_id: str,
    db_path: Path | str | None = None,
    checkpoint_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Resume a failed workflow from its LangGraph SQLite checkpoint after clearing failure injection."""
    target_db = str(db_path or DB_PATH)
    target_ckpt = str(checkpoint_db_path or CHECKPOINT_DB_PATH)

    with db_session(target_db) as conn:
        run_row = conn.execute("SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not run_row:
            raise ValueError(f"Workflow run '{run_id}' not found.")
        thread_id = run_row["checkpoint_thread_id"]
        failed_node = run_row["failed_node"]
        conn.execute(
            "UPDATE workflow_runs SET status = 'RUNNING', inject_failure_node = '', error_message = '' WHERE run_id = ?",
            (run_id,),
        )
        log_audit(
            conn,
            f"aud_{uuid.uuid4().hex[:12]}",
            run_id,
            "human:operator",
            "WORKFLOW_RESUMED_FROM_CHECKPOINT",
            "workflow_run",
            run_id,
            {"resumed_failed_node": failed_node, "checkpoint_thread_id": thread_id},
            utc_now_iso(),
        )

    ckpt_conn = sqlite3.connect(target_ckpt, check_same_thread=False)
    try:
        saver = SqliteSaver(ckpt_conn)
        graph = build_esg_graph(saver)
        config = {"configurable": {"thread_id": thread_id}}
        graph.update_state(config, {"inject_failure_node": "", "resumed_from_failure": True})
        final_state = graph.invoke(None, config=config)
        return {
            "run_id": run_id,
            "status": "RESUMED",
            "resumed_failed_node": failed_node,
            "completed_agents": final_state.get("completed_agents", []),
            "status_counts": final_state.get("status_counts", {}),
            "calc_summary": final_state.get("calc_summary", {}),
            "report_outputs": final_state.get("report_outputs", {}),
        }
    finally:
        ckpt_conn.close()


def resolve_conflict_and_update(
    conflict_id: str,
    resolution_status: str,
    resolved_by: str,
    resolution_notes: str = "",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Apply human approval decision to a detected conflict and update questionnaire & audit lineage."""
    target_db = str(db_path or DB_PATH)
    now = utc_now_iso()

    with db_session(target_db) as conn:
        cf = conn.execute("SELECT * FROM conflicts WHERE id = ?", (conflict_id,)).fetchone()
        if not cf:
            raise ValueError(f"Conflict '{conflict_id}' not found.")
        cf_dict = dict(cf)
        conn.execute(
            """
            UPDATE conflicts
            SET resolution_status = ?, resolved_by = ?, resolution_notes = ?, resolved_at = ?
            WHERE id = ?
            """,
            (resolution_status, resolved_by, resolution_notes, now, conflict_id),
        )

        if resolution_status in ("APPROVED_SOURCE_A", "APPROVED_SOURCE_B"):
            chosen_val = cf_dict["source_a_value"] if resolution_status == "APPROVED_SOURCE_A" else cf_dict["source_b_value"]
            chosen_unit = cf_dict["source_a_unit"] if resolution_status == "APPROVED_SOURCE_A" else cf_dict["source_b_unit"]
            chosen_ev = cf_dict["source_a_evidence_id"] if resolution_status == "APPROVED_SOURCE_A" else cf_dict["source_b_evidence_id"]
            chosen_lbl = cf_dict["source_a_label"] if resolution_status == "APPROVED_SOURCE_A" else cf_dict["source_b_label"]
            new_answer = (
                f"Human-Approved Value: {chosen_val:,.2f} {chosen_unit} from {chosen_lbl} "
                f"(Approved by {resolved_by})."
            )
            conn.execute(
                """
                UPDATE questionnaire_items
                SET status = 'ANSWERED',
                    answer_text = ?,
                    numeric_answer = ?,
                    answer_unit = ?,
                    primary_evidence_id = ?,
                    compliance_reason = ?,
                    updated_at = ?
                WHERE run_id = ? AND (conflict_id = ? OR expected_metric_key = ?)
                """,
                (
                    new_answer,
                    chosen_val,
                    chosen_unit,
                    chosen_ev,
                    f"Conflict resolved by {resolved_by} ({resolution_status}). {resolution_notes}".strip(),
                    now,
                    cf_dict["run_id"],
                    conflict_id,
                    cf_dict["metric_key"],
                ),
            )
            conn.execute(
                "UPDATE calculations SET status = 'verified' WHERE run_id = ? AND metric_key = ?",
                (cf_dict["run_id"], cf_dict["metric_key"]),
            )
        else:
            conn.execute(
                """
                UPDATE questionnaire_items
                SET compliance_reason = ?, updated_at = ?
                WHERE run_id = ? AND (conflict_id = ? OR expected_metric_key = ?)
                """,
                (
                    f"Escalated for clarification by {resolved_by}: {resolution_notes}".strip(),
                    now,
                    cf_dict["run_id"],
                    conflict_id,
                    cf_dict["metric_key"],
                ),
            )

        log_audit(
            conn,
            f"aud_{uuid.uuid4().hex[:12]}",
            cf_dict["run_id"],
            f"human:{resolved_by}",
            "CONFLICT_RESOLVED",
            "conflict",
            conflict_id,
            {
                "resolution_status": resolution_status,
                "notes": resolution_notes,
                "metric_key": cf_dict["metric_key"],
            },
            now,
        )

    return {"conflict_id": conflict_id, "resolution_status": resolution_status, "resolved_at": now}
