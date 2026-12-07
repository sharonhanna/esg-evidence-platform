"""Deterministic compliance engine enforcing the 5 typed ESG questionnaire statuses."""

from __future__ import annotations

from typing import Any

from esg_platform.models.schemas import QuestionnaireStatus

# Threshold rules that can prove genuine NON_COMPLIANT when evidence is present
COMPLIANCE_THRESHOLDS: dict[str, dict[str, Any]] = {
    "data_privacy_breaches": {
        "max_allowed": 0.0,
        "rule": "BRSR Principle 9: Zero substantiated customer data privacy breaches required.",
    },
    "ltifr": {
        "max_allowed": 1.5,
        "rule": "BRSR Principle 3 Safety Threshold: LTIFR above 1.5 per million hours triggers safety non-compliance.",
    },
    "board_independence_pct": {
        "min_required": 33.33,
        "rule": "SEBI LODR / BRSR Governance: Minimum 33.33% independent directors required on the Board.",
    },
}

NON_COMPLIANCE_MARKERS = (
    "no policy in place",
    "not compliant",
    "non-compliant",
    "regulatory penalty imposed",
    "failed compliance audit",
    "fine levied",
)


def evaluate_compliance(
    mapped_questions: list[dict[str, Any]],
    calculations: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    framework: str = "BRSR",
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Assign typed statuses (ANSWERED, NOT_DISCLOSED, NOT_APPLICABLE, NON_COMPLIANT, CONFLICT).

    Crucially separates missing disclosure (NOT_DISCLOSED) from proven non-compliance (NON_COMPLIANT).
    """
    conflict_by_metric = {c["metric_key"]: c for c in conflicts if c["resolution_status"] == "PENDING_REVIEW"}
    conflict_by_qcode = {c["question_code"]: c for c in conflicts if c.get("question_code") and c["resolution_status"] == "PENDING_REVIEW"}

    calc_by_scope: dict[str, list[dict[str, Any]]] = {}
    for c in calculations:
        calc_by_scope.setdefault(c["scope"], []).append(c)

    evaluated: list[dict[str, Any]] = []
    counts: dict[str, int] = {s.value: 0 for s in QuestionnaireStatus}

    for q in mapped_questions:
        app_rule = (q.get("applicability_rule") or "always").lower()
        metric_key = q.get("expected_metric_key", "")
        q_code = q.get("question_code", "")
        answer_text = q.get("answer_text", "")
        num_val = q.get("numeric_answer")
        primary_ev = q.get("primary_evidence_id")
        calc_id = None

        # Attach deterministic Scope 1 / 2 / 3 calculation totals when question asks for emissions
        q_low = q["question_text"].lower()
        if "scope 1" in q_low and calc_by_scope.get("Scope 1"):
            s1_total = float(sum(float(c["emissions_t_co2e"]) for c in calc_by_scope["Scope 1"]))
            calc_id = calc_by_scope["Scope 1"][0]["id"]
            if not primary_ev:
                primary_ev = calc_by_scope["Scope 1"][0].get("source_evidence_id")
            answer_text = (
                f"Calculated Scope 1 Emissions: {s1_total:,.3f} tCO2e "
                f"({sum(float(c['emissions_kg_co2e']) for c in calc_by_scope['Scope 1']):,.2f} kg CO2e) "
                f"across {len(calc_by_scope['Scope 1'])} verified fuel stream(s)."
            )
            num_val = float(round(s1_total, 3))
        elif "scope 2" in q_low and calc_by_scope.get("Scope 2"):
            loc_calcs = [
                c
                for c in calc_by_scope["Scope 2"]
                if c["method"] in ("location_based", "location_based_gross_equivalent")
            ]
            mkt_calcs = [
                c for c in calc_by_scope["Scope 2"] if c["method"] in ("location_based", "market_based")
            ]
            s2_loc = float(sum(float(c["emissions_t_co2e"]) for c in loc_calcs))
            s2_mkt = float(sum(float(c["emissions_t_co2e"]) for c in mkt_calcs))
            calc_id = loc_calcs[0]["id"] if loc_calcs else calc_by_scope["Scope 2"][0]["id"]
            if not primary_ev:
                primary_ev = calc_by_scope["Scope 2"][0].get("source_evidence_id")
            answer_text = (
                f"Calculated Scope 2 Emissions — Location-Based: {s2_loc:,.3f} tCO2e; "
                f"Market-Based: {s2_mkt:,.3f} tCO2e (CEA v20.0 & I-REC factors)."
            )
            num_val = float(round(s2_loc, 3))
        elif "scope 3" in q_low and calc_by_scope.get("Scope 3"):
            s3_total = float(sum(float(c["emissions_t_co2e"]) for c in calc_by_scope["Scope 3"]))
            calc_id = calc_by_scope["Scope 3"][0]["id"]
            if not primary_ev:
                primary_ev = calc_by_scope["Scope 3"][0].get("source_evidence_id")
            answer_text = (
                f"Calculated Selected Scope 3 Emissions: {s3_total:,.3f} tCO2e "
                f"across {len(calc_by_scope['Scope 3'])} category stream(s)."
            )
            num_val = float(round(s3_total, 3))

        # 1. Applicability check
        if any(tag in app_rule for tag in ("not_applicable", "exempt", "na_if_service")):
            status = QuestionnaireStatus.NOT_APPLICABLE.value
            reason = f"Applicability rule '{app_rule}' marks this {framework} disclosure as not applicable."
            answer_text = answer_text or "Not Applicable per documented organizational boundary / sector rule."
        # 2. Conflict check (never silently pick a value)
        elif metric_key in conflict_by_metric or q_code in conflict_by_qcode:
            c_obj = conflict_by_qcode.get(q_code) or conflict_by_metric[metric_key]
            status = QuestionnaireStatus.CONFLICT.value
            reason = (
                f"Unresolved {c_obj['conflict_type']} detected: {c_obj['source_a_label']} "
                f"({c_obj['source_a_value']} {c_obj['source_a_unit']}) vs "
                f"{c_obj['source_b_label']} ({c_obj['source_b_value']} {c_obj['source_b_unit']}). "
                "Human review required before final sign-off."
            )
        # 3. Missing evidence -> NOT_DISCLOSED (never NON_COMPLIANT!)
        elif not primary_ev and not answer_text:
            status = QuestionnaireStatus.NOT_DISCLOSED.value
            reason = (
                "No supporting evidence found in uploaded documents. "
                "Classified as NOT_DISCLOSED (missing disclosure does not imply non-compliance)."
            )
        else:
            # 4. Evidence exists -> check quantitative & qualitative compliance rules
            is_non_compliant = False
            reason = f"Supported by verified primary/retrieved evidence under {framework}."

            if any(marker in answer_text.lower() for marker in NON_COMPLIANCE_MARKERS):
                is_non_compliant = True
                reason = f"Evidence explicitly establishes a compliance failure under {framework} rules."
            elif metric_key in COMPLIANCE_THRESHOLDS and num_val is not None:
                rule = COMPLIANCE_THRESHOLDS[metric_key]
                if "max_allowed" in rule and num_val > rule["max_allowed"]:
                    is_non_compliant = True
                    reason = f"Value {num_val} exceeds threshold {rule['max_allowed']}. {rule['rule']}"
                elif "min_required" in rule and num_val < rule["min_required"]:
                    is_non_compliant = True
                    reason = f"Value {num_val} is below minimum {rule['min_required']}. {rule['rule']}"

            status = (
                QuestionnaireStatus.NON_COMPLIANT.value
                if is_non_compliant
                else QuestionnaireStatus.ANSWERED.value
            )

        counts[status] += 1
        evaluated.append(
            {
                **q,
                "answer_text": answer_text,
                "numeric_answer": num_val,
                "primary_evidence_id": primary_ev,
                "calculation_id": calc_id,
                "conflict_id": (
                    (conflict_by_qcode.get(q_code) or conflict_by_metric.get(metric_key) or {}).get("id")
                    if status == QuestionnaireStatus.CONFLICT.value
                    else None
                ),
                "status": status,
                "compliance_reason": reason,
            }
        )

    return evaluated, counts
