"""Honest 25-metric mini-benchmark across two corporate BRSR reports and a planted conflict fixture."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any

import pymupdf as fitz

from esg_platform.agents.workflow import run_esg_workflow
from esg_platform.db.database import db_session, init_db, rows_to_dicts
from esg_platform.services.default_questionnaire import DEFAULT_BRSR_QUESTIONS
from esg_platform.services.demo_loader import ensure_sample_files_on_disk, register_document_in_db


def _create_second_brsr_pdf(path: Path) -> None:
    """Create a second corporate BRSR report with varied wording and an explicit non-compliance case."""
    doc = fitz.open()
    p1 = doc.new_page(width=595, height=842)
    lines = [
        ("MERIDIAN AUTO COMPONENTS LTD — BRSR DISCLOSURE FY2024-25", 15, True),
        ("Company: Meridian Auto Components Ltd | Reporting Period: FY2024-25 | Facility: Pune Facility", 10, False),
        ("Annual Revenue: 890 INR Cr in FY2024-25.", 10, False),
        ("Grid Electricity Consumption (Pune Facility, FY2024-25): 250,000 kWh.", 10, False),
        ("Renewable Electricity (Wind PPA, Pune Facility, FY2024-25): 60,000 kWh.", 10, False),
        ("Diesel Consumption (DG Sets, Pune Facility, FY2024-25): 12,000 L.", 10, False),
        ("Total Water Withdrawal (Pune Facility, FY2024-25): 48,000 kL.", 10, False),
        ("Total Waste Generated (Pune Facility, FY2024-25): 195 tonnes.", 10, False),
        ("Total Permanent Employees (FTE): 1,150 FTE.", 10, False),
        ("Women Employees Representation: 26.0 %.", 10, False),
        ("Lost Time Injury Frequency Rate (LTIFR): 1.85 per million hours worked.", 10, False),
        ("Independent Directors on Board: 40 %.", 10, False),
        ("Substantiated Data Privacy Breaches: 2 incidents reported to CERT-In.", 10, False),
    ]
    y = 60
    for text, size, bold in lines:
        p1.insert_text((45, y), text, fontsize=size, fontname="hebo" if bold else "helv")
        y += 22
    doc.save(str(path))
    doc.close()


GROUND_TRUTH_ITEMS: list[dict[str, Any]] = [
    # Company A (Vardhman Precision Tech Ltd) - 15 items
    {"id": "GT-01", "company": "Vardhman", "metric_key": "electricity_grid_india", "expected_val": 100000.0, "unit": "kWh", "q_code": "BRSR-P6-E1", "expected_status": "CONFLICT", "expect_conflict": True},
    {"id": "GT-02", "company": "Vardhman", "metric_key": "electricity_renewable_ppa", "expected_val": 45000.0, "unit": "kWh", "q_code": "BRSR-P6-E2", "expected_status": "ANSWERED"},
    {"id": "GT-03", "company": "Vardhman", "metric_key": "diesel_consumption", "expected_val": 18500.0, "unit": "L", "q_code": "BRSR-P6-E3", "expected_status": "ANSWERED"},
    {"id": "GT-04", "company": "Vardhman", "metric_key": "natural_gas_consumption", "expected_val": 12000.0, "unit": "m3", "q_code": "BRSR-P6-E4", "expected_status": "ANSWERED"},
    {"id": "GT-05", "company": "Vardhman", "metric_key": "water_withdrawal", "expected_val": 82000.0, "unit": "kL", "q_code": "BRSR-P6-W1", "expected_status": "ANSWERED"},
    {"id": "GT-06", "company": "Vardhman", "metric_key": "water_recycled", "expected_val": 31500.0, "unit": "kL", "q_code": "BRSR-P6-W2", "expected_status": "ANSWERED"},
    {"id": "GT-07", "company": "Vardhman", "metric_key": "waste_generated", "expected_val": 410.0, "unit": "tonnes", "q_code": "BRSR-P6-WA1", "expected_status": "ANSWERED"},
    {"id": "GT-08", "company": "Vardhman", "metric_key": "waste_recycled", "expected_val": 345.0, "unit": "tonnes", "q_code": "BRSR-P6-WA2", "expected_status": "ANSWERED"},
    {"id": "GT-09", "company": "Vardhman", "metric_key": "business_air_travel", "expected_val": 240000.0, "unit": "pkm", "q_code": "GHG-S3-CAT6", "expected_status": "ANSWERED"},
    {"id": "GT-10", "company": "Vardhman", "metric_key": "road_freight_transport", "expected_val": 180000.0, "unit": "tkm", "q_code": "GHG-S3-CAT4", "expected_status": "ANSWERED"},
    {"id": "GT-11", "company": "Vardhman", "metric_key": "total_employees", "expected_val": 2400.0, "unit": "FTE", "q_code": "BRSR-P3-S1", "expected_status": "ANSWERED"},
    {"id": "GT-12", "company": "Vardhman", "metric_key": "women_employees_pct", "expected_val": 34.5, "unit": "%", "q_code": "BRSR-P3-S2", "expected_status": "ANSWERED"},
    {"id": "GT-13", "company": "Vardhman", "metric_key": "ltifr", "expected_val": 0.42, "unit": "per million hours", "q_code": "BRSR-P3-S3", "expected_status": "ANSWERED"},
    {"id": "GT-14", "company": "Vardhman", "metric_key": "coal_consumption", "expected_val": None, "unit": "", "q_code": "BRSR-P6-COAL", "expected_status": "NOT_APPLICABLE"},
    {"id": "GT-15", "company": "Vardhman", "metric_key": "biodiversity_fines", "expected_val": None, "unit": "", "q_code": "GRI-2-27", "expected_status": "NOT_DISCLOSED"},
    # Company B (Meridian Auto Components Ltd) - 10 items
    {"id": "GT-16", "company": "Meridian", "metric_key": "electricity_grid_india", "expected_val": 250000.0, "unit": "kWh", "q_code": "BRSR-P6-E1", "expected_status": "ANSWERED"},
    {"id": "GT-17", "company": "Meridian", "metric_key": "electricity_renewable_ppa", "expected_val": 60000.0, "unit": "kWh", "q_code": "BRSR-P6-E2", "expected_status": "ANSWERED"},
    {"id": "GT-18", "company": "Meridian", "metric_key": "diesel_consumption", "expected_val": 12000.0, "unit": "L", "q_code": "BRSR-P6-E3", "expected_status": "ANSWERED"},
    {"id": "GT-19", "company": "Meridian", "metric_key": "water_withdrawal", "expected_val": 48000.0, "unit": "kL", "q_code": "BRSR-P6-W1", "expected_status": "ANSWERED"},
    {"id": "GT-20", "company": "Meridian", "metric_key": "waste_generated", "expected_val": 195.0, "unit": "tonnes", "q_code": "BRSR-P6-WA1", "expected_status": "ANSWERED"},
    {"id": "GT-21", "company": "Meridian", "metric_key": "total_employees", "expected_val": 1150.0, "unit": "FTE", "q_code": "BRSR-P3-S1", "expected_status": "ANSWERED"},
    {"id": "GT-22", "company": "Meridian", "metric_key": "women_employees_pct", "expected_val": 26.0, "unit": "%", "q_code": "BRSR-P3-S2", "expected_status": "ANSWERED"},
    {"id": "GT-23", "company": "Meridian", "metric_key": "ltifr", "expected_val": 1.85, "unit": "per million hours", "q_code": "BRSR-P3-S3", "expected_status": "NON_COMPLIANT"},
    {"id": "GT-24", "company": "Meridian", "metric_key": "board_independence_pct", "expected_val": 40.0, "unit": "%", "q_code": "BRSR-P1-G1", "expected_status": "ANSWERED"},
    {"id": "GT-25", "company": "Meridian", "metric_key": "data_privacy_breaches", "expected_val": 2.0, "unit": "count", "q_code": "BRSR-P9-G3", "expected_status": "NON_COMPLIANT"},
]


def run_honest_benchmark() -> dict[str, Any]:
    """Run real workflow pipelines on 25 hand-labelled items and compute honest accuracy metrics."""
    t0 = time.perf_counter()
    files = ensure_sample_files_on_disk()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db_a = tmp / "bench_a.db"
        ckpt_a = tmp / "ckpt_a.db"
        init_db(db_a)
        doc_a1 = register_document_in_db(files["pdf"], "pdf", "primary", "Vardhman Precision Tech Ltd", "FY2024-25", "Chennai Plant", db_a)
        doc_a2 = register_document_in_db(files["xlsx"], "xlsx", "primary", "Vardhman Precision Tech Ltd", "FY2024-25", "Chennai Plant", db_a)
        doc_a3 = register_document_in_db(files["docx"], "docx", "primary", "Vardhman Precision Tech Ltd", "FY2024-25", "Consolidated", db_a)
        res_a = run_esg_workflow(
            objective="Benchmark Company A",
            framework="BRSR",
            company="Vardhman Precision Tech Ltd",
            reporting_year="FY2024-25",
            document_ids=[doc_a1["id"], doc_a2["id"], doc_a3["id"]],
            questions=DEFAULT_BRSR_QUESTIONS,
            db_path=db_a,
            checkpoint_db_path=ckpt_a,
        )

        db_b = tmp / "bench_b.db"
        ckpt_b = tmp / "ckpt_b.db"
        init_db(db_b)
        pdf_b = tmp / "Meridian_Auto_BRSR_FY2024_25.pdf"
        _create_second_brsr_pdf(pdf_b)
        doc_b = register_document_in_db(pdf_b, "pdf", "primary", "Meridian Auto Components Ltd", "FY2024-25", "Pune Facility", db_b)
        res_b = run_esg_workflow(
            objective="Benchmark Company B",
            framework="BRSR",
            company="Meridian Auto Components Ltd",
            reporting_year="FY2024-25",
            document_ids=[doc_b["id"]],
            questions=DEFAULT_BRSR_QUESTIONS,
            db_path=db_b,
            checkpoint_db_path=ckpt_b,
        )

        with db_session(db_a) as ca:
            met_a = rows_to_dicts(ca.execute("SELECT * FROM extracted_metrics").fetchall())
            q_a = {r["question_code"]: r for r in rows_to_dicts(ca.execute("SELECT * FROM questionnaire_items WHERE run_id = ?", (res_a["run_id"],)).fetchall())}
            conf_a = rows_to_dicts(ca.execute("SELECT * FROM conflicts WHERE run_id = ?", (res_a["run_id"],)).fetchall())

        with db_session(db_b) as cb:
            met_b = rows_to_dicts(cb.execute("SELECT * FROM extracted_metrics").fetchall())
            q_b = {r["question_code"]: r for r in rows_to_dicts(cb.execute("SELECT * FROM questionnaire_items WHERE run_id = ?", (res_b["run_id"],)).fetchall())}
            conf_b = rows_to_dicts(cb.execute("SELECT * FROM conflicts WHERE run_id = ?", (res_b["run_id"],)).fetchall())

    extract_total = 0
    extract_correct = 0
    q_total = len(GROUND_TRUTH_ITEMS)
    q_correct = 0
    evidence_supported = 0
    evidence_expected = 0
    conflict_expected = 0
    conflict_detected = 0
    item_results: list[dict[str, Any]] = []
    failure_analysis: list[str] = []

    for gt in GROUND_TRUTH_ITEMS:
        is_a = gt["company"] == "Vardhman"
        metrics = met_a if is_a else met_b
        q_map = q_a if is_a else q_b
        confs = conf_a if is_a else conf_b

        matched_m = [m for m in metrics if m["metric_key"] == gt["metric_key"]]
        ext_ok = None
        actual_ext_val = None
        if gt["expected_val"] is not None:
            extract_total += 1
            for m in matched_m:
                if m.get("numeric_value") is not None and abs(float(m["numeric_value"]) - gt["expected_val"]) < 1e-2:
                    ext_ok = True
                    actual_ext_val = m["numeric_value"]
                    break
            if ext_ok is None:
                ext_ok = False
                actual_ext_val = matched_m[0]["numeric_value"] if matched_m else None
                failure_analysis.append(f"{gt['id']} ({gt['company']} {gt['metric_key']}): expected {gt['expected_val']}, got {actual_ext_val}")
            else:
                extract_correct += 1

        q_row = q_map.get(gt["q_code"], {})
        actual_status = q_row.get("status", "MISSING")
        q_ok = actual_status == gt["expected_status"]
        if q_ok:
            q_correct += 1
        else:
            failure_analysis.append(f"{gt['id']} ({gt['company']} {gt['q_code']}): expected status {gt['expected_status']}, got {actual_status}")

        if gt["expected_status"] in ("ANSWERED", "NON_COMPLIANT", "CONFLICT"):
            evidence_expected += 1
            if q_row.get("primary_evidence_id"):
                evidence_supported += 1

        if gt.get("expect_conflict"):
            conflict_expected += 1
            if any(c["metric_key"] == gt["metric_key"] for c in confs):
                conflict_detected += 1

        item_results.append(
            {
                "id": gt["id"],
                "company": gt["company"],
                "metric_key": gt["metric_key"],
                "expected_val": gt["expected_val"],
                "extracted_val": actual_ext_val,
                "extraction_match": ext_ok,
                "q_code": gt["q_code"],
                "expected_status": gt["expected_status"],
                "actual_status": actual_status,
                "status_match": q_ok,
                "has_evidence": bool(q_row.get("primary_evidence_id")),
            }
        )

    runtime_s = round(time.perf_counter() - t0, 2)
    return {
        "sample_size": q_total,
        "extraction_sample_size": extract_total,
        "extraction_accuracy_pct": round(extract_correct / extract_total * 100.0, 1) if extract_total else 0.0,
        "questionnaire_accuracy_pct": round(q_correct / q_total * 100.0, 1) if q_total else 0.0,
        "evidence_coverage_pct": round(evidence_supported / evidence_expected * 100.0, 1) if evidence_expected else 0.0,
        "conflict_detection_pct": round(conflict_detected / conflict_expected * 100.0, 1) if conflict_expected else 0.0,
        "validation_pass_rate_pct": round(q_correct / q_total * 100.0, 1) if q_total else 0.0,
        "runtime_seconds": runtime_s,
        "item_results": item_results,
        "failure_analysis": failure_analysis,
    }


if __name__ == "__main__":
    print(json.dumps(run_honest_benchmark(), indent=2))
