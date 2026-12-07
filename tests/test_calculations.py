"""Unit tests for deterministic GHG calculations, unit conversions, and factor registry."""

from __future__ import annotations

import pytest

from esg_platform.db.seed_factors import EMISSION_FACTORS_SEED
from esg_platform.services.calculation_engine import (
    compute_single_emission,
    convert_unit,
    run_deterministic_calculations,
)


def _factor(fid: str) -> dict:
    return next(f for f in EMISSION_FACTORS_SEED if f["id"] == fid)


def test_unit_conversions() -> None:
    assert convert_unit(100.0, "MWh", "kWh") == pytest.approx(100_000.0)
    assert convert_unit(18.5, "kL", "L") == pytest.approx(18_500.0)
    assert convert_unit(2.5, "tonnes", "kg") == pytest.approx(2_500.0)


def test_invalid_inputs_raise() -> None:
    with pytest.raises(ValueError, match="negative"):
        convert_unit(-10.0, "kWh", "kWh")
    with pytest.raises(ValueError, match="Incompatible"):
        convert_unit(10.0, "kg", "kWh")


def test_cea_v20_scope2_calculation() -> None:
    cea = _factor("ef_cea_grid_v20")
    res = compute_single_emission(100.0, "MWh", cea, run_id="test_run")
    assert res["converted_value"] == pytest.approx(100_000.0)
    assert res["emissions_kg_co2e"] == pytest.approx(72_700.0)
    assert res["emissions_t_co2e"] == pytest.approx(72.7)
    assert "0.727" in res["formula"]
    assert "v20.0" in res["factor_version"]


def test_scope_1_2_3_and_intensity() -> None:
    metrics = [
        {"id": "m1", "evidence_id": "e1", "metric_key": "electricity_grid_india", "numeric_value": 100_000.0, "unit": "kWh", "facility": "Chennai", "reporting_year": "FY2024-25", "confidence": 0.95},
        {"id": "m2", "evidence_id": "e2", "metric_key": "electricity_renewable_ppa", "numeric_value": 45_000.0, "unit": "kWh", "facility": "Chennai", "reporting_year": "FY2024-25", "confidence": 0.95},
        {"id": "m3", "evidence_id": "e3", "metric_key": "diesel_consumption", "numeric_value": 10_000.0, "unit": "L", "facility": "Chennai", "reporting_year": "FY2024-25", "confidence": 0.95},
        {"id": "m4", "evidence_id": "e4", "metric_key": "business_air_travel", "numeric_value": 100_000.0, "unit": "pkm", "facility": "Chennai", "reporting_year": "FY2024-25", "confidence": 0.90},
        {"id": "m5", "evidence_id": "e5", "metric_key": "revenue_inr_cr", "numeric_value": 1000.0, "unit": "INR Cr", "facility": "Consolidated", "reporting_year": "FY2024-25", "confidence": 0.95},
        {"id": "m6", "evidence_id": "e6", "metric_key": "total_employees", "numeric_value": 1000.0, "unit": "FTE", "facility": "Consolidated", "reporting_year": "FY2024-25", "confidence": 0.95},
    ]
    calcs, summary = run_deterministic_calculations(metrics, EMISSION_FACTORS_SEED, run_id="r1")
    assert summary["scope1_kg_co2e"] == pytest.approx(26_800.0)
    assert summary["scope2_market_kg_co2e"] == pytest.approx(72_700.0)
    assert summary["scope2_location_kg_co2e"] == pytest.approx(105_415.0)
    assert summary["scope3_kg_co2e"] == pytest.approx(15_100.0)
    assert "tco2e_per_inr_cr" in summary["intensity_metrics"]
    assert "tco2e_per_employee" in summary["intensity_metrics"]
    assert len(calcs) == 5
