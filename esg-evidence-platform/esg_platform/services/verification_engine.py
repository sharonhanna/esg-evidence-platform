"""Verification & conflict detection engine across documents, periods, units, and data quality."""

from __future__ import annotations

import uuid
from typing import Any

from esg_platform.services.calculation_engine import convert_unit
from esg_platform.services.document_extractor import utc_now_iso


def detect_conflicts(
    metrics: list[dict[str, Any]],
    documents_by_id: dict[str, dict[str, Any]],
    run_id: str,
    tolerance_pct: float = 5.0,
) -> list[dict[str, Any]]:
    """Compare extracted metrics across independent sources and flag discrepancies without auto-picking."""
    conflicts: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()

    # Group by metric_key + facility + reporting_year
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for m in metrics:
        key = (m["metric_key"], m.get("facility", "Consolidated").lower(), m.get("reporting_year", "").lower())
        grouped.setdefault(key, []).append(m)

    for (metric_key, _fac, _yr), items in grouped.items():
        if len(items) < 2:
            continue

        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a = items[i]
                b = items[j]
                if a["document_id"] == b["document_id"]:
                    continue
                pair_sig = tuple(sorted([a["id"], b["id"]])) + (metric_key,)
                if pair_sig in seen_pairs:
                    continue
                seen_pairs.add(pair_sig)

                doc_a = documents_by_id.get(a["document_id"], {}).get("filename", a["document_id"])
                doc_b = documents_by_id.get(b["document_id"], {}).get("filename", b["document_id"])
                val_a = a.get("numeric_value")
                val_b = b.get("numeric_value")
                unit_a = a.get("unit", "")
                unit_b = b.get("unit", "")

                if val_a is None or val_b is None:
                    continue

                # Check unit compatibility
                try:
                    converted_b = convert_unit(float(val_b), unit_b, unit_a) if unit_a != unit_b else float(val_b)
                except ValueError:
                    conflicts.append(
                        {
                            "id": f"conf_{uuid.uuid4().hex[:12]}",
                            "run_id": run_id,
                            "metric_key": metric_key,
                            "question_code": "",
                            "conflict_type": "unit_mismatch",
                            "facility": a.get("facility", "Consolidated"),
                            "reporting_year": a.get("reporting_year", ""),
                            "source_a_metric_id": a["id"],
                            "source_a_evidence_id": a["evidence_id"],
                            "source_a_label": doc_a,
                            "source_a_value": float(val_a),
                            "source_a_unit": unit_a,
                            "source_b_metric_id": b["id"],
                            "source_b_evidence_id": b["evidence_id"],
                            "source_b_label": doc_b,
                            "source_b_value": float(val_b),
                            "source_b_unit": unit_b,
                            "variance_pct": 100.0,
                            "description": (
                                f"Incompatible units for {a['metric_label']}: "
                                f"{doc_a} reports '{val_a} {unit_a}' vs {doc_b} reports '{val_b} {unit_b}'."
                            ),
                            "resolution_status": "PENDING_REVIEW",
                            "resolved_by": "",
                            "resolution_notes": "",
                            "resolved_at": None,
                        }
                    )
                    continue

                denom = max(abs(float(val_a)), abs(converted_b), 1e-9)
                variance_pct = round(abs(float(val_a) - converted_b) / denom * 100.0, 2)

                conflict_type = None
                if a.get("boundary") != b.get("boundary"):
                    conflict_type = "boundary_mismatch"
                elif variance_pct > tolerance_pct:
                    if a.get("data_quality") != b.get("data_quality"):
                        conflict_type = "actual_vs_estimated"
                    else:
                        conflict_type = "value_mismatch"

                if conflict_type:
                    conflicts.append(
                        {
                            "id": f"conf_{uuid.uuid4().hex[:12]}",
                            "run_id": run_id,
                            "metric_key": metric_key,
                            "question_code": "",
                            "conflict_type": conflict_type,
                            "facility": a.get("facility", "Consolidated"),
                            "reporting_year": a.get("reporting_year", ""),
                            "source_a_metric_id": a["id"],
                            "source_a_evidence_id": a["evidence_id"],
                            "source_a_label": f"{doc_a} ({a.get('data_quality', 'actual')})",
                            "source_a_value": float(val_a),
                            "source_a_unit": unit_a,
                            "source_b_metric_id": b["id"],
                            "source_b_evidence_id": b["evidence_id"],
                            "source_b_label": f"{doc_b} ({b.get('data_quality', 'actual')})",
                            "source_b_value": round(converted_b, 4),
                            "source_b_unit": unit_a,
                            "variance_pct": variance_pct,
                            "description": (
                                f"{conflict_type.replace('_', ' ').title()} for {a['metric_label']} "
                                f"({a.get('facility', 'Consolidated')}, {a.get('reporting_year', '')}): "
                                f"{doc_a} states {val_a:,.2f} {unit_a} whereas {doc_b} states {converted_b:,.2f} {unit_a} "
                                f"({variance_pct}% discrepancy). System refused to silently pick a value."
                            ),
                            "resolution_status": "PENDING_REVIEW",
                            "resolved_by": "",
                            "resolution_notes": "",
                            "resolved_at": None,
                        }
                    )

    # Also detect period mismatch when same metric & facility has values across different annual periods (>35% jump)
    by_fac_metric: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for m in metrics:
        yr = m.get("reporting_year", "")
        if "-Q" in yr:
            continue
        by_fac_metric.setdefault((m["metric_key"], m.get("facility", "Consolidated").lower()), []).append(m)

    for (metric_key, _fac), items in by_fac_metric.items():
        years = {m.get("reporting_year", "") for m in items if m.get("reporting_year")}
        if len(years) > 1:
            sorted_items = sorted(items, key=lambda x: x.get("reporting_year", ""))
            first, last = sorted_items[0], sorted_items[-1]
            if first.get("reporting_year") != last.get("reporting_year") and first.get("numeric_value") and last.get("numeric_value"):
                v1, v2 = float(first["numeric_value"]), float(last["numeric_value"])
                if v1 > 0 and abs(v2 - v1) / v1 > 0.35:
                    doc_a = documents_by_id.get(first["document_id"], {}).get("filename", first["document_id"])
                    doc_b = documents_by_id.get(last["document_id"], {}).get("filename", last["document_id"])
                    pct = round(abs(v2 - v1) / v1 * 100.0, 2)
                    conflicts.append(
                        {
                            "id": f"conf_{uuid.uuid4().hex[:12]}",
                            "run_id": run_id,
                            "metric_key": metric_key,
                            "question_code": "",
                            "conflict_type": "period_mismatch",
                            "facility": first.get("facility", "Consolidated"),
                            "reporting_year": f"{first.get('reporting_year')} vs {last.get('reporting_year')}",
                            "source_a_metric_id": first["id"],
                            "source_a_evidence_id": first["evidence_id"],
                            "source_a_label": f"{doc_a} ({first.get('reporting_year')})",
                            "source_a_value": v1,
                            "source_a_unit": first.get("unit", ""),
                            "source_b_metric_id": last["id"],
                            "source_b_evidence_id": last["evidence_id"],
                            "source_b_label": f"{doc_b} ({last.get('reporting_year')})",
                            "source_b_value": v2,
                            "source_b_unit": last.get("unit", ""),
                            "variance_pct": pct,
                            "description": (
                                f"Cross-period variance ({pct}%) for {first['metric_label']}: "
                                f"{first.get('reporting_year')} = {v1:,.2f} vs {last.get('reporting_year')} = {v2:,.2f}."
                            ),
                            "resolution_status": "PENDING_REVIEW",
                            "resolved_by": "",
                            "resolution_notes": "",
                            "resolved_at": None,
                        }
                    )

    return conflicts
