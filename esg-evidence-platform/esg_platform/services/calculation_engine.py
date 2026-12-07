"""Deterministic GHG calculation engine with unit conversion and versioned factor registry."""

from __future__ import annotations

import uuid
from typing import Any

from esg_platform.services.document_extractor import utc_now_iso

# Unit conversion multipliers to canonical denominator units
UNIT_CONVERSIONS: dict[tuple[str, str], float] = {
    # Energy -> kWh
    ("kWh", "kWh"): 1.0,
    ("MWh", "kWh"): 1000.0,
    ("GWh", "kWh"): 1_000_000.0,
    ("GJ", "kWh"): 277.7778,
    # Volume -> L
    ("L", "L"): 1.0,
    ("kL", "L"): 1000.0,
    ("ML", "L"): 1_000_000.0,
    ("m3", "L"): 1000.0,
    # Volume -> m3
    ("m3", "m3"): 1.0,
    ("L", "m3"): 0.001,
    ("kL", "m3"): 1.0,
    # Mass -> kg
    ("kg", "kg"): 1.0,
    ("tonnes", "kg"): 1000.0,
    # Distance -> pkm / tkm
    ("pkm", "pkm"): 1.0,
    ("km", "pkm"): 1.0,
    ("tkm", "tkm"): 1.0,
}


def convert_unit(value: float, from_unit: str, to_unit: str) -> float:
    """Deterministically convert activity data to the emission factor's denominator unit."""
    if value < 0:
        raise ValueError(f"Activity value cannot be negative: {value}")
    src = (from_unit or "").strip()
    dst = (to_unit or "").strip()
    if src == dst:
        return float(value)
    key = (src, dst)
    if key not in UNIT_CONVERSIONS:
        raise ValueError(f"Incompatible or unsupported unit conversion: '{src}' -> '{dst}'")
    return float(value) * UNIT_CONVERSIONS[key]


def compute_single_emission(
    activity_value: float,
    activity_unit: str,
    factor_row: dict[str, Any],
    run_id: str = "adhoc",
    metric_key: str = "",
    facility: str = "Consolidated",
    reporting_year: str = "FY2024-25",
    source_metric_id: str | None = None,
    source_evidence_id: str | None = None,
    status: str = "verified",
) -> dict[str, Any]:
    """Perform Python-only GHG emission arithmetic with complete formula and factor lineage."""
    target_unit = factor_row["denominator_unit"]
    converted = convert_unit(activity_value, activity_unit, target_unit)
    factor_val = float(factor_row["factor_value"])
    emissions_kg = round(converted * factor_val, 4)
    emissions_t = round(emissions_kg / 1000.0, 6)

    if activity_unit != target_unit:
        formula = (
            f"({activity_value:,.4g} {activity_unit} -> {converted:,.4g} {target_unit}) "
            f"x {factor_val} {factor_row['numerator_unit']}/{target_unit} = {emissions_kg:,.2f} kg CO2e ({emissions_t:,.3f} tCO2e)"
        )
    else:
        formula = (
            f"{converted:,.4g} {target_unit} x {factor_val} {factor_row['numerator_unit']}/{target_unit} "
            f"= {emissions_kg:,.2f} kg CO2e ({emissions_t:,.3f} tCO2e)"
        )

    return {
        "id": f"calc_{uuid.uuid4().hex[:12]}",
        "run_id": run_id,
        "scope": factor_row["scope"],
        "method": factor_row["method"],
        "metric_key": metric_key or factor_row["factor_key"],
        "facility": facility,
        "reporting_year": reporting_year,
        "activity_value": float(activity_value),
        "activity_unit": activity_unit,
        "converted_value": round(converted, 4),
        "converted_unit": target_unit,
        "factor_id": factor_row["id"],
        "factor_value": factor_val,
        "factor_unit": f"{factor_row['numerator_unit']}/{target_unit}",
        "factor_source": factor_row["source_name"],
        "factor_version": f"v{factor_row['version']} ({factor_row['publication_year']})",
        "emissions_kg_co2e": emissions_kg,
        "emissions_t_co2e": emissions_t,
        "formula": formula,
        "source_metric_id": source_metric_id,
        "source_evidence_id": source_evidence_id,
        "status": status,
        "created_at": utc_now_iso(),
    }


def run_deterministic_calculations(
    metrics: list[dict[str, Any]],
    factors: list[dict[str, Any]],
    run_id: str,
    conflicting_metric_keys: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Calculate Scope 1, Scope 2 (location & market), Scope 3, and intensity KPIs."""
    active_factors = {f["factor_key"]: f for f in factors if f.get("is_active", 1) == 1}
    conflicting_keys = conflicting_metric_keys or set()

    calculations: list[dict[str, Any]] = []
    # Deduplicate same metric_key + facility + year if non-conflicting (prefer highest confidence)
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for m in metrics:
        if m.get("numeric_value") is None:
            continue
        k = (m["metric_key"], m.get("facility", "Consolidated"), m.get("reporting_year", ""))
        grouped.setdefault(k, []).append(m)

    revenue_cr: float | None = None
    total_fte: float | None = None

    for (metric_key, facility, year), group in grouped.items():
        best_metric = sorted(group, key=lambda x: x.get("confidence", 0.0), reverse=True)[0]
        if metric_key == "revenue_inr_cr":
            revenue_cr = float(best_metric["numeric_value"])
            continue
        if metric_key == "total_employees":
            total_fte = float(best_metric["numeric_value"])
            continue
        if metric_key not in active_factors:
            continue

        factor_row = active_factors[metric_key]
        calc_status = "pending_conflict_resolution" if metric_key in conflicting_keys else "verified"
        try:
            calc = compute_single_emission(
                activity_value=float(best_metric["numeric_value"]),
                activity_unit=best_metric.get("unit") or factor_row["denominator_unit"],
                factor_row=factor_row,
                run_id=run_id,
                metric_key=metric_key,
                facility=facility,
                reporting_year=year,
                source_metric_id=best_metric["id"],
                source_evidence_id=best_metric["evidence_id"],
                status=calc_status,
            )
            calculations.append(calc)
        except ValueError:
            continue

        # For renewable PPA electricity, also compute location-based baseline vs market-based zero
        if metric_key == "electricity_renewable_ppa" and "electricity_grid_india" in active_factors:
            grid_factor = dict(active_factors["electricity_grid_india"])
            grid_factor["method"] = "location_based_gross_equivalent"
            try:
                loc_equiv = compute_single_emission(
                    activity_value=float(best_metric["numeric_value"]),
                    activity_unit=best_metric.get("unit") or grid_factor["denominator_unit"],
                    factor_row=grid_factor,
                    run_id=run_id,
                    metric_key="electricity_renewable_location_equiv",
                    facility=facility,
                    reporting_year=year,
                    source_metric_id=best_metric["id"],
                    source_evidence_id=best_metric["evidence_id"],
                    status=calc_status,
                )
                calculations.append(loc_equiv)
            except ValueError:
                pass

    scope1_kg = sum(c["emissions_kg_co2e"] for c in calculations if c["scope"] == "Scope 1")
    scope2_loc_kg = sum(
        c["emissions_kg_co2e"]
        for c in calculations
        if c["scope"] == "Scope 2" and c["method"] in ("location_based", "location_based_gross_equivalent")
    )
    scope2_mkt_kg = sum(
        c["emissions_kg_co2e"]
        for c in calculations
        if c["scope"] == "Scope 2" and c["method"] in ("location_based", "market_based")
    )
    scope3_kg = sum(c["emissions_kg_co2e"] for c in calculations if c["scope"] == "Scope 3")
    total_loc_kg = scope1_kg + scope2_loc_kg + scope3_kg

    intensity: dict[str, float] = {}
    s1_s2_tonnes = (scope1_kg + scope2_loc_kg) / 1000.0
    if revenue_cr and revenue_cr > 0:
        intensity["tco2e_per_inr_cr"] = round(s1_s2_tonnes / revenue_cr, 4)
    if total_fte and total_fte > 0:
        intensity["tco2e_per_employee"] = round(s1_s2_tonnes / total_fte, 4)

    summary = {
        "calculations_performed": len(calculations),
        "scope1_kg_co2e": round(scope1_kg, 2),
        "scope2_location_kg_co2e": round(scope2_loc_kg, 2),
        "scope2_market_kg_co2e": round(scope2_mkt_kg, 2),
        "scope3_kg_co2e": round(scope3_kg, 2),
        "total_kg_co2e": round(total_loc_kg, 2),
        "intensity_metrics": intensity,
    }
    return calculations, summary
