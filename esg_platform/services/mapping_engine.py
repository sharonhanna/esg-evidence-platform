"""Semantic + rule-assisted ESG questionnaire mapping engine (template-free)."""

from __future__ import annotations

import os
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from esg_platform.services.rag_engine import HybridRAGEngine

# Semantic concept anchors for canonical ESG metrics (works across arbitrary question wording)
CANONICAL_CONCEPTS: dict[str, str] = {
    "electricity_grid_india": "grid electricity consumption purchased power energy kWh MWh Scope 2 location-based",
    "electricity_renewable_ppa": "renewable electricity solar wind green energy PPA I-REC market-based Scope 2",
    "diesel_consumption": "diesel fuel consumption DG sets generator fleet stationary mobile Scope 1 litres",
    "petrol_consumption": "petrol gasoline fuel company vehicles fleet Scope 1",
    "natural_gas_consumption": "natural gas PNG boiler process heating Scope 1",
    "lpg_consumption": "LPG liquefied petroleum gas thermal canteen Scope 1",
    "coal_consumption": "coal consumption captive power steam coal Scope 1",
    "scope1_reported": "Scope 1 direct GHG emissions CO2e",
    "scope2_reported": "Scope 2 indirect electricity GHG emissions CO2e",
    "business_air_travel": "Scope 3 business air travel flights passenger-km",
    "road_freight_transport": "Scope 3 upstream downstream logistics freight transport tonne-km",
    "water_withdrawal": "freshwater water withdrawal consumption kL ML BRSR P6",
    "water_recycled": "water recycled reused zero liquid discharge ZLD",
    "waste_generated": "waste generated hazardous solid municipal tonnes",
    "waste_recycled": "waste recycled recovered diverted landfill",
    "total_employees": "permanent employees workforce headcount FTE",
    "women_employees_pct": "women employees female representation gender diversity percentage",
    "ltifr": "LTIFR lost time injury frequency rate occupational health safety",
    "training_hours_per_employee": "average training hours skill upgradation ESG training per employee",
    "board_independence_pct": "independent directors board governance composition percentage",
    "revenue_inr_cr": "annual revenue turnover financial intensity denominator INR",
    "csr_spend_inr_cr": "CSR corporate social responsibility expenditure community spend",
    "data_privacy_breaches": "data privacy cybersecurity customer data breaches incidents",
    "whistleblower_policy": "whistleblower vigil mechanism grievance redressal ethics policy",
    "human_rights_policy": "human rights policy child labour forced labour minimum wages",
    "ghg_reduction_target": "net zero GHG emissions reduction target decarbonization roadmap",
}


def map_questions_to_evidence(
    questions: list[dict[str, Any]],
    metrics: list[dict[str, Any]],
    chunks: list[dict[str, Any]],
    company: str = "",
    reporting_year: str = "",
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Map arbitrary questionnaire fields to canonical metrics and top retrieved evidence."""
    rag = HybridRAGEngine(chunks)
    concept_keys = list(CANONICAL_CONCEPTS.keys())
    concept_texts = [CANONICAL_CONCEPTS[k] for k in concept_keys]
    vec = TfidfVectorizer(
        ngram_range=(1, 2),
        stop_words="english",
        token_pattern=r"(?u)\b[a-zA-Z0-9]{3,}\b",
    )
    concept_matrix = vec.fit_transform(concept_texts)

    metrics_by_key: dict[str, list[dict[str, Any]]] = {}
    for m in metrics:
        metrics_by_key.setdefault(m["metric_key"], []).append(m)

    mapped_results: list[dict[str, Any]] = []
    methods = {"semantic_metric": 0, "hybrid_rag_policy": 0, "unmapped": 0}

    for q in questions:
        q_text = q["question_text"]
        q_vec = vec.transform([q_text])
        sims = cosine_similarity(q_vec, concept_matrix).flatten()
        best_idx = int(sims.argmax())
        best_score = float(sims[best_idx])
        expected_key = concept_keys[best_idx] if best_score >= 0.20 else ""

        # Check if question asks specifically for Scope 1, Scope 2, or Scope 3 calculated totals
        low_q = q_text.lower()
        if "scope 1" in low_q and ("emission" in low_q or "ghg" in low_q):
            expected_key = "scope1_reported"
        elif "scope 2" in low_q and ("emission" in low_q or "ghg" in low_q):
            expected_key = "scope2_reported"
        elif "scope 3" in low_q and ("emission" in low_q or "ghg" in low_q):
            expected_key = "business_air_travel"

        rag_hits = rag.retrieve(
            query=q_text,
            top_k=4,
            company_filter=company,
            year_filter=reporting_year,
        )

        matched_metrics = metrics_by_key.get(expected_key, [])
        primary_evidence_id = None
        supporting_ids: list[str] = []
        answer_text = ""
        numeric_answer: float | None = None
        answer_unit = ""
        confidence = 0.0

        if matched_metrics:
            best_m = sorted(matched_metrics, key=lambda x: x.get("confidence", 0.0), reverse=True)[0]
            primary_evidence_id = best_m["evidence_id"]
            supporting_ids = [m["evidence_id"] for m in matched_metrics] + [
                h["id"] for h in rag_hits if h["id"] not in [m["evidence_id"] for m in matched_metrics]
            ]
            numeric_answer = best_m.get("numeric_value")
            answer_unit = best_m.get("unit", "")
            answer_text = (
                f"{best_m['metric_label']}: {best_m['raw_value']} "
                f"(Facility: {best_m.get('facility', 'Consolidated')}, Period: {best_m.get('reporting_year', '')}, "
                f"Quality: {best_m.get('data_quality', 'actual')})"
            )
            confidence = float(best_m.get("confidence", 0.88))
            methods["semantic_metric"] += 1
        elif rag_hits and rag_hits[0]["semantic_score"] >= 0.14 and rag_hits[0]["hybrid_score"] >= 0.30:
            top_hit = rag_hits[0]
            primary_evidence_id = top_hit["id"]
            supporting_ids = [h["id"] for h in rag_hits]
            answer_text = top_hit["text"][:320]
            confidence = float(min(0.9, round(0.55 + float(top_hit["hybrid_score"]) * 0.4, 3)))
            methods["hybrid_rag_policy"] += 1
        else:
            methods["unmapped"] += 1

        mapped_results.append(
            {
                **q,
                "expected_metric_key": expected_key,
                "answer_text": answer_text,
                "numeric_answer": numeric_answer,
                "answer_unit": answer_unit,
                "primary_evidence_id": primary_evidence_id,
                "supporting_evidence_ids": supporting_ids[:5],
                "confidence": round(confidence, 3),
                "llm_assisted": False,  # mapping is local TF-IDF + BM25; no LLM call is made here
            }
        )

    return mapped_results, methods
