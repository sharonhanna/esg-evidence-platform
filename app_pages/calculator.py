"""Deterministic Emissions Calculator & Versioned Factor Registry page."""

from __future__ import annotations

import streamlit as st

from esg_platform.db.database import db_session, rows_to_dicts
from esg_platform.services.calculation_engine import compute_single_emission
from esg_platform.ui_helpers import render_data_table

st.title(":material/calculate: Deterministic GHG emissions calculator")
st.caption("Python executes every unit conversion and emission formula using the versioned SQLite factor registry — zero LLM arithmetic.")

run_id = st.session_state.get("selected_run_id")

with db_session() as conn:
    factors = rows_to_dicts(conn.execute("SELECT * FROM emission_factors ORDER BY scope ASC, factor_key ASC").fetchall())
    calcs = (
        rows_to_dicts(conn.execute("SELECT * FROM calculations WHERE run_id = ? ORDER BY scope ASC", (run_id,)).fetchall())
        if run_id
        else []
    )

if calcs:
    s1 = sum(c["emissions_t_co2e"] for c in calcs if c["scope"] == "Scope 1")
    s2_loc = sum(
        c["emissions_t_co2e"]
        for c in calcs
        if c["scope"] == "Scope 2" and c["method"] in ("location_based", "location_based_gross_equivalent")
    )
    s2_mkt = sum(
        c["emissions_t_co2e"]
        for c in calcs
        if c["scope"] == "Scope 2" and c["method"] in ("location_based", "market_based")
    )
    s3 = sum(c["emissions_t_co2e"] for c in calcs if c["scope"] == "Scope 3")

    with st.container(horizontal=True):
        st.metric("Scope 1 (Direct)", f"{s1:,.2f} tCO2e", border=True)
        st.metric("Scope 2 (Location-based)", f"{s2_loc:,.2f} tCO2e", border=True)
        st.metric("Scope 2 (Market-based)", f"{s2_mkt:,.2f} tCO2e", border=True)
        st.metric("Scope 3 (Selected)", f"{s3:,.2f} tCO2e", border=True)

    with st.container(border=True):
        st.subheader(f":material/functions: Verified calculation ledger ({run_id})")
        chart_rows = [
            {"metric_key": c["metric_key"], "emissions_t_co2e": c["emissions_t_co2e"], "scope": c["scope"]}
            for c in calcs
        ]
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis"},
                "dataset": {"source": chart_rows},
                "xAxis": {"type": "category", "axisLabel": {"rotate": 20}},
                "yAxis": {"type": "value", "name": "tCO2e"},
                "series": [{"type": "bar", "encode": {"x": "metric_key", "y": "emissions_t_co2e"}}],
            },
            alt="Calculated GHG emissions in tCO2e by activity stream",
        )
        calc_cols = [
            "scope",
            "method",
            "metric_key",
            "facility",
            "activity_value",
            "activity_unit",
            "factor_value",
            "factor_unit",
            "factor_version",
            "formula",
            "emissions_t_co2e",
            "status",
        ]
        render_data_table(
            calcs,
            columns=calc_cols,
            alt="Deterministic GHG calculations with exact formulas and factor versions",
        )
else:
    st.info("Run the workflow to populate automated Scope 1, 2, and 3 calculations, or test the interactive calculator below.")

with st.container(border=True):
    st.subheader(":material/tune: Interactive deterministic calculator")
    factor_labels = {
        f["id"]: f"{f['scope']} · {f['activity_type']} (v{f['version']}, {f['publication_year']}) — {f['factor_value']} {f['numerator_unit']}/{f['denominator_unit']}"
        for f in factors
    }
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        chosen_fid = st.selectbox("Select versioned emission factor", options=[f["id"] for f in factors], format_func=lambda x: factor_labels[x])
    chosen_factor = next(f for f in factors if f["id"] == chosen_fid)
    with col2:
        act_val = st.number_input("Activity data value", min_value=0.0, value=100000.0, step=1000.0)
    with col3:
        unit_choices = {
            "kWh": ["kWh", "MWh", "GWh", "GJ"],
            "L": ["L", "kL", "ML", "m3"],
            "m3": ["m3", "L", "kL"],
            "kg": ["kg", "tonnes"],
            "pkm": ["pkm", "km"],
            "tkm": ["tkm"],
        }.get(chosen_factor["denominator_unit"], [chosen_factor["denominator_unit"]])
        act_unit = st.selectbox("Input unit", options=unit_choices)

    try:
        adhoc = compute_single_emission(activity_value=act_val, activity_unit=act_unit, factor_row=chosen_factor)
        st.success(f"**Formula:** `{adhoc['formula']}`\n\n**Source:** {adhoc['factor_source']} ({adhoc['factor_version']})", title=f"Result: {adhoc['emissions_t_co2e']:,.4f} tCO2e")
    except ValueError as exc:
        st.error(str(exc))

with st.container(border=True):
    st.subheader(":material/verified: Versioned emission-factor registry (SQLite)")
    f_cols = [
        "id", "scope", "method", "activity_type", "region", "factor_value",
        "numerator_unit", "denominator_unit", "version", "publication_year", "is_active", "source_name",
    ]
    render_data_table(
        factors,
        columns=f_cols,
        alt="Versioned emission factor registry",
    )
