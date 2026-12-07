"""Integration tests for the 12-agent workflow, typed compliance, conflict resolution, failure recovery, and FastAPI."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from esg_platform.agents.workflow import (
    resolve_conflict_and_update,
    resume_esg_workflow,
    run_esg_workflow,
)
from esg_platform.db.database import db_session, init_db, rows_to_dicts
from esg_platform.services.compliance_engine import evaluate_compliance
from esg_platform.services.demo_loader import load_demo_dataset


def test_12_agent_workflow_and_conflict_resolution(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    ckpt_path = tmp_path / "ckpt.db"
    init_db(db_path)
    demo = load_demo_dataset(db_path)
    doc_ids = [d["id"] for d in demo["documents"]]

    res = run_esg_workflow(
        objective="Test full 12-agent pipeline",
        framework="BRSR",
        company="Vardhman Precision Tech Ltd",
        reporting_year="FY2024-25",
        document_ids=doc_ids,
        db_path=db_path,
        checkpoint_db_path=ckpt_path,
    )
    assert res["status"] == "COMPLETED"
    assert len(res["completed_agents"]) == 12
    assert res["status_counts"]["CONFLICT"] >= 1
    assert res["status_counts"]["NOT_APPLICABLE"] >= 1
    assert res["status_counts"]["NOT_DISCLOSED"] >= 1
    assert res["status_counts"]["ANSWERED"] >= 15

    with db_session(db_path) as conn:
        conflicts = rows_to_dicts(conn.execute("SELECT * FROM conflicts WHERE run_id = ?", (res["run_id"],)).fetchall())
        assert len(conflicts) >= 1
        elec_conf = next(c for c in conflicts if c["metric_key"] == "electricity_grid_india")
        assert elec_conf["resolution_status"] == "PENDING_REVIEW"

    resolved = resolve_conflict_and_update(
        conflict_id=elec_conf["id"],
        resolution_status="APPROVED_SOURCE_B",
        resolved_by="QA Reviewer",
        resolution_notes="Verified meter ledger",
        db_path=db_path,
    )
    assert resolved["resolution_status"] == "APPROVED_SOURCE_B"

    with db_session(db_path) as conn:
        q_item = conn.execute(
            "SELECT * FROM questionnaire_items WHERE run_id = ? AND question_code = 'BRSR-P6-E1'",
            (res["run_id"],),
        ).fetchone()
        assert q_item["status"] == "ANSWERED"


def test_failure_injection_and_checkpoint_resume(tmp_path: Path) -> None:
    db_path = tmp_path / "fail_test.db"
    ckpt_path = tmp_path / "fail_ckpt.db"
    init_db(db_path)
    demo = load_demo_dataset(db_path)
    doc_ids = [d["id"] for d in demo["documents"]]

    failed_res = run_esg_workflow(
        objective="Test controlled failure & checkpoint resume",
        framework="BRSR",
        company="Vardhman Precision Tech Ltd",
        reporting_year="FY2024-25",
        document_ids=doc_ids,
        inject_failure_node="calculation",
        db_path=db_path,
        checkpoint_db_path=ckpt_path,
    )
    assert failed_res["status"] == "FAILED"
    assert failed_res["failed_node"] == "calculation"
    assert failed_res["can_resume"] is True

    resumed_res = resume_esg_workflow(
        run_id=failed_res["run_id"],
        db_path=db_path,
        checkpoint_db_path=ckpt_path,
    )
    assert resumed_res["status"] == "RESUMED"
    assert len(resumed_res["completed_agents"]) == 12

    with db_session(db_path) as conn:
        calc_execs = rows_to_dicts(
            conn.execute(
                "SELECT * FROM agent_executions WHERE run_id = ? AND agent_id = 'calculation' ORDER BY attempt ASC",
                (failed_res["run_id"],),
            ).fetchall()
        )
        assert len(calc_execs) == 2
        assert calc_execs[0]["status"] == "FAILED"
        assert calc_execs[1]["status"] == "RECOVERED"


def test_missing_disclosure_is_not_non_compliant() -> None:
    mapped = [
        {
            "question_code": "Q-MISS",
            "framework": "BRSR",
            "pillar": "Governance",
            "question_text": "Disclose marine biodiversity penalties.",
            "expected_metric_key": "",
            "applicability_rule": "always",
            "answer_text": "",
            "numeric_answer": None,
            "primary_evidence_id": None,
        },
        {
            "question_code": "Q-FAIL",
            "framework": "BRSR",
            "pillar": "Governance",
            "question_text": "Substantiated data privacy breaches.",
            "expected_metric_key": "data_privacy_breaches",
            "applicability_rule": "always",
            "answer_text": "2 incidents reported",
            "numeric_answer": 2.0,
            "primary_evidence_id": "ev_1",
        },
    ]
    evaluated, counts = evaluate_compliance(mapped, calculations=[], conflicts=[], framework="BRSR")
    assert evaluated[0]["status"] == "NOT_DISCLOSED"
    assert evaluated[1]["status"] == "NON_COMPLIANT"
    assert counts["NOT_DISCLOSED"] == 1
    assert counts["NON_COMPLIANT"] == 1


def test_fastapi_endpoints() -> None:
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        agents = client.get("/agents")
        assert agents.status_code == 200
        assert len(agents.json()) == 12

        factors = client.get("/factors")
        assert factors.status_code == 200
        assert len(factors.json()) >= 10
