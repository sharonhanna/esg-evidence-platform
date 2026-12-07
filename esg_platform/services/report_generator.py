"""Structured ESG assurance report & completed questionnaire exporter."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from esg_platform.config import EXPORTS_DIR
from esg_platform.services.document_extractor import utc_now_iso


def generate_assurance_outputs(
    run_id: str,
    framework: str,
    company: str,
    reporting_year: str,
    questions: list[dict[str, Any]],
    calculations: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    agent_executions: list[dict[str, Any]],
    export_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate Markdown assurance report, JSON lineage bundle, and CSV completed questionnaire."""
    out_dir = export_dir or EXPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / f"esg_assurance_report_{run_id}.md"
    json_path = out_dir / f"esg_lineage_{run_id}.json"
    csv_path = out_dir / f"esg_questionnaire_{run_id}.csv"

    total_q = len(questions)
    with_evidence = sum(1 for q in questions if q.get("primary_evidence_id"))
    coverage_pct = round((with_evidence / total_q * 100.0), 2) if total_q else 0.0

    status_counts: dict[str, int] = {}
    for q in questions:
        st = q["status"]
        status_counts[st] = status_counts.get(st, 0) + 1

    scope1_t = sum(c["emissions_t_co2e"] for c in calculations if c["scope"] == "Scope 1")
    scope2_loc_t = sum(
        c["emissions_t_co2e"]
        for c in calculations
        if c["scope"] == "Scope 2" and c["method"] in ("location_based", "location_based_gross_equivalent")
    )
    scope2_mkt_t = sum(
        c["emissions_t_co2e"]
        for c in calculations
        if c["scope"] == "Scope 2" and c["method"] in ("location_based", "market_based")
    )
    scope3_t = sum(c["emissions_t_co2e"] for c in calculations if c["scope"] == "Scope 3")

    lines = [
        f"# ESG Evidence Intelligence & Assurance Report ({framework})",
        "",
        f"- **Run ID:** `{run_id}`",
        f"- **Company:** {company or 'Demo Enterprise'}",
        f"- **Reporting Period:** {reporting_year}",
        f"- **Generated At (UTC):** {utc_now_iso()}",
        f"- **Evidence Coverage:** {with_evidence}/{total_q} ({coverage_pct}%)",
        "",
        "## 1. Compliance Status Summary",
        "",
        "| Status | Count |",
        "| --- | ---: |",
    ]
    for st, cnt in sorted(status_counts.items()):
        lines.append(f"| `{st}` | {cnt} |")

    lines.extend(
        [
            "",
            "## 2. Deterministic GHG Emissions Ledger",
            "",
            f"- **Scope 1 (Direct):** {scope1_t:,.3f} tCO2e",
            f"- **Scope 2 (Location-Based):** {scope2_loc_t:,.3f} tCO2e",
            f"- **Scope 2 (Market-Based):** {scope2_mkt_t:,.3f} tCO2e",
            f"- **Scope 3 (Selected Categories):** {scope3_t:,.3f} tCO2e",
            "",
            "| Scope | Metric | Activity | Factor | Formula | Emissions (tCO2e) |",
            "| --- | --- | --- | --- | --- | ---: |",
        ]
    )
    for c in calculations:
        lines.append(
            f"| {c['scope']} ({c['method']}) | {c['metric_key']} | {c['activity_value']} {c['activity_unit']} | "
            f"{c['factor_value']} {c['factor_unit']} ({c['factor_version']}) | `{c['formula']}` | {c['emissions_t_co2e']:,.3f} |"
        )

    lines.extend(["", "## 3. Conflicts & Escalations", ""])
    if conflicts:
        for cf in conflicts:
            lines.append(
                f"- **{cf['conflict_type']}** (`{cf['resolution_status']}`): {cf['description']}"
            )
    else:
        lines.append("- No cross-source conflicts detected.")

    lines.extend(["", "## 4. Questionnaire Disclosures", ""])
    for q in questions:
        lines.append(
            f"- **{q['question_code']} [{q['status']}]** — {q['question_text']}\n"
            f"  - Answer: {q.get('answer_text') or 'N/A'}\n"
            f"  - Compliance Note: {q.get('compliance_reason')}\n"
            f"  - Primary Evidence ID: `{q.get('primary_evidence_id') or 'None'}`"
        )

    md_path.write_text("\n".join(lines), encoding="utf-8")

    bundle = {
        "run_id": run_id,
        "framework": framework,
        "company": company,
        "reporting_year": reporting_year,
        "generated_at": utc_now_iso(),
        "evidence_coverage_pct": coverage_pct,
        "status_counts": status_counts,
        "emissions_summary_tco2e": {
            "scope1": round(scope1_t, 4),
            "scope2_location": round(scope2_loc_t, 4),
            "scope2_market": round(scope2_mkt_t, 4),
            "scope3": round(scope3_t, 4),
        },
        "calculations": calculations,
        "conflicts": conflicts,
        "questions": questions,
        "agent_executions": agent_executions,
    }
    json_path.write_text(json.dumps(bundle, indent=2, default=str), encoding="utf-8")

    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "question_code",
                "framework",
                "pillar",
                "status",
                "question_text",
                "answer_text",
                "numeric_answer",
                "answer_unit",
                "confidence",
                "primary_evidence_id",
                "calculation_id",
                "conflict_id",
                "compliance_reason",
            ],
        )
        writer.writeheader()
        for q in questions:
            writer.writerow({k: q.get(k, "") for k in writer.fieldnames})

    return {
        "report_markdown_path": str(md_path),
        "report_json_path": str(json_path),
        "questionnaire_csv_path": str(csv_path),
        "total_questions": total_q,
        "evidence_coverage_pct": coverage_pct,
    }
