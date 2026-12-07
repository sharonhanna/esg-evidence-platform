"""Deterministic + pattern-based ESG metric extraction with optional LLM assistance."""

from __future__ import annotations

import re
import uuid
from typing import Any

from esg_platform.services.document_extractor import utc_now_iso

METRIC_PATTERNS: list[dict[str, Any]] = [
    {
        "metric_key": "electricity_grid_india",
        "metric_label": "Grid Electricity Consumption",
        "keywords": ("grid electricity", "electricity consumption", "purchased electricity", "grid power"),
        "default_unit": "kWh",
        "allowed_units": r"(?:MWh|kWh|GWh|GJ)",
    },
    {
        "metric_key": "electricity_renewable_ppa",
        "metric_label": "Renewable Electricity (Solar / Wind / PPA)",
        "keywords": ("renewable electricity", "solar power", "green electricity", "renewable energy", "ppa electricity"),
        "default_unit": "kWh",
        "allowed_units": r"(?:MWh|kWh|GWh|GJ)",
    },
    {
        "metric_key": "diesel_consumption",
        "metric_label": "Diesel Fuel Consumption",
        "keywords": ("diesel consumption", "diesel fuel", "hsd diesel", "dg set diesel", "diesel used"),
        "default_unit": "L",
        "allowed_units": r"(?:kL|KL|litres|liters|L|l)",
    },
    {
        "metric_key": "petrol_consumption",
        "metric_label": "Petrol / Gasoline Consumption",
        "keywords": ("petrol consumption", "gasoline consumption", "petrol used"),
        "default_unit": "L",
        "allowed_units": r"(?:kL|KL|litres|liters|L|l)",
    },
    {
        "metric_key": "natural_gas_consumption",
        "metric_label": "Natural Gas Consumption",
        "keywords": ("natural gas consumption", "natural gas used", "png consumption"),
        "default_unit": "m3",
        "allowed_units": r"(?:SCM|scm|m3|Nm3|kWh|GJ)",
    },
    {
        "metric_key": "lpg_consumption",
        "metric_label": "LPG Consumption",
        "keywords": ("lpg consumption", "liquefied petroleum gas", "lpg used"),
        "default_unit": "kg",
        "allowed_units": r"(?:tonnes|tonne|MT|t|kg)",
    },
    {
        "metric_key": "coal_consumption",
        "metric_label": "Coal Consumption",
        "keywords": ("coal consumption", "steam coal", "bituminous coal"),
        "default_unit": "kg",
        "allowed_units": r"(?:tonnes|tonne|MT|t|kg)",
    },
    {
        "metric_key": "business_air_travel",
        "metric_label": "Business Air Travel (Scope 3 Cat 6)",
        "keywords": ("business air travel", "air travel distance", "employee flights"),
        "default_unit": "pkm",
        "allowed_units": r"(?:pkm|passenger-km|km)",
    },
    {
        "metric_key": "road_freight_transport",
        "metric_label": "Road Freight Logistics (Scope 3 Cat 4/9)",
        "keywords": ("road freight", "freight transport", "goods transport"),
        "default_unit": "tkm",
        "allowed_units": r"(?:tkm|tonne-km)",
    },
    {
        "metric_key": "water_withdrawal",
        "metric_label": "Total Water Withdrawal",
        "keywords": ("total water withdrawal", "water consumption", "freshwater withdrawal", "water withdrawn"),
        "default_unit": "kL",
        "allowed_units": r"(?:ML|kL|KL|m3|litres|L)",
    },
    {
        "metric_key": "water_recycled",
        "metric_label": "Water Recycled / Reused",
        "keywords": ("water recycled", "recycled water", "water reused"),
        "default_unit": "kL",
        "allowed_units": r"(?:ML|kL|KL|m3|%)",
    },
    {
        "metric_key": "waste_generated",
        "metric_label": "Total Waste Generated",
        "keywords": ("total waste generated", "hazardous and non-hazardous waste", "waste generated"),
        "default_unit": "tonnes",
        "allowed_units": r"(?:tonnes|tonne|MT|kg|t)",
    },
    {
        "metric_key": "waste_recycled",
        "metric_label": "Waste Recycled / Diverted",
        "keywords": ("waste recycled", "waste diverted", "recycled waste"),
        "default_unit": "tonnes",
        "allowed_units": r"(?:tonnes|tonne|MT|kg|t|%)",
    },
    {
        "metric_key": "total_employees",
        "metric_label": "Total Permanent Employees",
        "keywords": ("total permanent employees", "total employees", "headcount", "full-time employees", "fte"),
        "default_unit": "FTE",
        "allowed_units": r"(?:employees|FTE|headcount|persons)",
    },
    {
        "metric_key": "women_employees_pct",
        "metric_label": "Women Representation in Workforce (%)",
        "keywords": ("women employees", "female representation", "gender diversity", "women in workforce"),
        "default_unit": "%",
        "allowed_units": r"(?:%|percent)",
    },
    {
        "metric_key": "ltifr",
        "metric_label": "Lost Time Injury Frequency Rate (LTIFR)",
        "keywords": ("ltifr", "lost time injury frequency rate", "injury rate"),
        "default_unit": "per million hours",
        "allowed_units": r"(?:per million hours|per 1M hours)",
    },
    {
        "metric_key": "training_hours_per_employee",
        "metric_label": "Average Training Hours per Employee",
        "keywords": ("training hours per employee", "average training hours", "esg training hours"),
        "default_unit": "hours",
        "allowed_units": r"(?:hours|hrs)",
    },
    {
        "metric_key": "board_independence_pct",
        "metric_label": "Independent Directors on Board (%)",
        "keywords": ("independent directors", "board independence", "independent board"),
        "default_unit": "%",
        "allowed_units": r"(?:%|percent)",
    },
    {
        "metric_key": "revenue_inr_cr",
        "metric_label": "Annual Revenue (INR Crore)",
        "keywords": ("annual revenue", "total revenue", "turnover"),
        "default_unit": "INR Cr",
        "allowed_units": r"(?:INR\s*Cr|Cr|crore|USD\s*M)",
    },
    {
        "metric_key": "scope1_reported",
        "metric_label": "Company-Reported Scope 1 Emissions",
        "keywords": ("reported scope 1", "total scope 1 emissions", "scope 1 ghg"),
        "default_unit": "tCO2e",
        "allowed_units": r"(?:tCO2e|tCO2|kg\s*CO2e|MTCO2e)",
    },
    {
        "metric_key": "scope2_reported",
        "metric_label": "Company-Reported Scope 2 Emissions",
        "keywords": ("reported scope 2", "total scope 2 emissions", "scope 2 ghg"),
        "default_unit": "tCO2e",
        "allowed_units": r"(?:tCO2e|tCO2|kg\s*CO2e|MTCO2e)",
    },
    {
        "metric_key": "csr_spend_inr_cr",
        "metric_label": "CSR Expenditure (INR Crore)",
        "keywords": ("csr expenditure", "csr spend", "corporate social responsibility spend"),
        "default_unit": "INR Cr",
        "allowed_units": r"(?:INR\s*Cr|Cr|crore)",
    },
    {
        "metric_key": "data_privacy_breaches",
        "metric_label": "Substantiated Data Privacy Breaches",
        "keywords": ("data privacy breaches", "cybersecurity incidents", "customer data breaches"),
        "default_unit": "incidents",
        "allowed_units": r"(?:incidents|breaches|count)",
    },
]


def _normalize_unit(unit: str, default_unit: str) -> str:
    u = (unit or "").strip()
    if not u:
        return default_unit
    low = u.lower()
    mapping = {
        "kwh": "kWh",
        "mwh": "MWh",
        "gwh": "GWh",
        "gj": "GJ",
        "l": "L",
        "litres": "L",
        "liters": "L",
        "kl": "kL",
        "ml": "ML",
        "m3": "m3",
        "scm": "m3",
        "nm3": "m3",
        "kg": "kg",
        "t": "tonnes",
        "mt": "tonnes",
        "tonne": "tonnes",
        "tonnes": "tonnes",
        "pkm": "pkm",
        "passenger-km": "pkm",
        "tkm": "tkm",
        "tonne-km": "tkm",
        "tco2e": "tCO2e",
        "tco2": "tCO2e",
        "kg co2e": "kg CO2e",
        "percent": "%",
        "%": "%",
        "hrs": "hours",
        "hours": "hours",
        "fte": "FTE",
        "employees": "FTE",
        "persons": "FTE",
    }
    return mapping.get(low, u)


def _extract_number_and_unit(text: str, allowed_units: str, default_unit: str) -> tuple[str, float, str] | None:
    # Strip bracketed source prefixes like [Word Table 1, Row 3] or [Sheet: ...] before numeric extraction
    clean_text = re.sub(r"^\[[^\]]+\]\s*", "", text)
    num_pat = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"

    # Prefer numbers followed immediately by an allowed unit
    if allowed_units:
        pat_with_unit = re.compile(
            rf"(?<!\d)({num_pat})\s*({allowed_units})(?!\w)",
            re.IGNORECASE,
        )
        m = pat_with_unit.search(clean_text)
        if m:
            raw_num = m.group(1)
            val = float(raw_num.replace(",", ""))
            unit = _normalize_unit(m.group(2), default_unit)
            return raw_num, val, unit

    # Fallback: look for Value/Quantity/Total: <number> (e.g. Excel cell pairs "Quantity: 45000 | Unit: kWh")
    pat_val = re.compile(
        rf"(?:value|quantity|total|amount|count|rate|spend|reading|ltifr)?\s*[:=]\s*({num_pat})(?:\s*(%|kWh|MWh|L|kL|kg|tonnes|MT|m3|pkm|tkm|INR\s*Cr|hours|FTE|tCO2e|incidents))?",
        re.IGNORECASE,
    )
    matches = list(pat_val.finditer(clean_text))
    if matches:
        unit_hint_m = re.search(r"Unit:\s*([A-Za-z0-9%]+)", clean_text, re.IGNORECASE)
        hinted_unit = unit_hint_m.group(1) if unit_hint_m else ""
        for m in matches:
            val = float(m.group(1).replace(",", ""))
            if 2018 <= val <= 2030 and not m.group(2) and default_unit not in ("incidents", "count"):
                continue
            unit = _normalize_unit(m.group(2) or hinted_unit, default_unit)
            return m.group(1), val, unit

    return None


def extract_metrics_from_chunks(
    chunks: list[dict[str, Any]],
    default_company: str = "",
    default_year: str = "FY2024-25",
) -> list[dict[str, Any]]:
    """Extract normalized ESG metrics with lineage to exact evidence chunks."""
    metrics: list[dict[str, Any]] = []

    for chk in chunks:
        if chk.get("is_duplicate"):
            continue
        text = chk["text"]
        low = text.lower()
        if "headers:" in low:
            continue

        data_quality = "estimated" if any(w in low for w in ("estimated", "estimate", "provisional", "approx")) else "actual"
        boundary = "equity_share" if "equity share" in low else "operational_control"
        method = "cell_parser" if chk.get("sheet_name") else "text_pattern_parser"
        qtr_match = re.search(r"\b(Q[1-4])\b", text)
        rep_year = chk.get("reporting_year") or default_year
        if qtr_match and qtr_match.group(1) not in rep_year:
            rep_year = f"{rep_year}-{qtr_match.group(1)}"

        for spec in METRIC_PATTERNS:
            if not any(kw in low for kw in spec["keywords"]):
                continue
            parsed = _extract_number_and_unit(text, spec["allowed_units"], spec["default_unit"])
            if not parsed:
                continue
            raw_num, num_val, unit = parsed
            conf = 0.94 if chk.get("sheet_name") else 0.89
            if data_quality == "estimated":
                conf -= 0.06
            metrics.append(
                {
                    "id": f"met_{uuid.uuid4().hex[:12]}",
                    "document_id": chk["document_id"],
                    "evidence_id": chk["id"],
                    "metric_key": spec["metric_key"],
                    "metric_label": spec["metric_label"],
                    "raw_value": f"{raw_num} {unit}".strip(),
                    "numeric_value": num_val,
                    "unit": unit,
                    "reporting_year": rep_year,
                    "company": chk.get("company") or default_company,
                    "facility": chk.get("facility") or "Consolidated",
                    "boundary": boundary,
                    "data_quality": data_quality,
                    "confidence": round(conf, 3),
                    "extraction_method": method,
                    "created_at": utc_now_iso(),
                }
            )
            break

    return metrics
