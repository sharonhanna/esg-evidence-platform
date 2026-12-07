-- ESG Evidence Intelligence & Assurance Platform
-- Relational SQLite Schema (documents, evidence, factor registry, calculations,
-- questionnaires, conflicts/approvals, 12-agent registry, workflow runs & audit trail)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    file_type TEXT NOT NULL,           -- pdf, xlsx, docx, csv, web
    file_path TEXT NOT NULL,
    sha256_hash TEXT NOT NULL,
    source_tier TEXT NOT NULL DEFAULT 'primary', -- primary, secondary
    company TEXT DEFAULT '',
    reporting_year TEXT DEFAULT '',
    facility TEXT DEFAULT '',
    page_count INTEGER DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'uploaded',
    uploaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence_chunks (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    normalized_hash TEXT NOT NULL,
    is_duplicate INTEGER NOT NULL DEFAULT 0,
    duplicate_of_id TEXT,
    page_number INTEGER,               -- 1-based for PDF
    bbox_json TEXT,                    -- JSON: [x0, y0, x1, y1] in PDF points
    page_width REAL,
    page_height REAL,
    sheet_name TEXT,                   -- Excel sheet
    cell_ref TEXT,                     -- Excel cell e.g. B12 or B12:D12
    is_hidden_sheet INTEGER DEFAULT 0,
    formula_text TEXT,                 -- Original Excel formula if any
    paragraph_index INTEGER,           -- Word paragraph/table index
    source_url TEXT,                   -- Web retrieval URL
    retrieved_at TEXT,                 -- Retrieval timestamp
    source_tier TEXT NOT NULL DEFAULT 'primary',
    company TEXT DEFAULT '',
    reporting_year TEXT DEFAULT '',
    facility TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_evidence_doc ON evidence_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_evidence_hash ON evidence_chunks(normalized_hash);

CREATE TABLE IF NOT EXISTS extracted_metrics (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    evidence_id TEXT NOT NULL REFERENCES evidence_chunks(id) ON DELETE CASCADE,
    metric_key TEXT NOT NULL,          -- Canonical metric key e.g. electricity_consumption
    metric_label TEXT NOT NULL,
    raw_value TEXT NOT NULL,
    numeric_value REAL,
    unit TEXT DEFAULT '',
    reporting_year TEXT DEFAULT '',
    company TEXT DEFAULT '',
    facility TEXT DEFAULT '',
    boundary TEXT DEFAULT 'operational_control',
    data_quality TEXT DEFAULT 'actual', -- actual, estimated
    confidence REAL NOT NULL DEFAULT 0.0,
    extraction_method TEXT NOT NULL,   -- regex_table, cell_parser, llm_assisted
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_metrics_key ON extracted_metrics(metric_key);

CREATE TABLE IF NOT EXISTS emission_factors (
    id TEXT PRIMARY KEY,
    factor_key TEXT NOT NULL,
    scope TEXT NOT NULL,               -- Scope 1, Scope 2, Scope 3
    method TEXT NOT NULL DEFAULT 'default', -- location_based, market_based, fuel_combustion, spend_based
    activity_type TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT 'India',
    factor_value REAL NOT NULL,
    numerator_unit TEXT NOT NULL,      -- kg CO2e
    denominator_unit TEXT NOT NULL,    -- kWh, L, kg, km, etc.
    source_name TEXT NOT NULL,         -- e.g. CEA CO2 Baseline Database v20.0
    source_url TEXT DEFAULT '',
    publication_year INTEGER NOT NULL,
    version TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    notes TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS calculations (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    method TEXT NOT NULL,
    metric_key TEXT NOT NULL,
    facility TEXT DEFAULT '',
    reporting_year TEXT DEFAULT '',
    activity_value REAL NOT NULL,
    activity_unit TEXT NOT NULL,
    converted_value REAL NOT NULL,
    converted_unit TEXT NOT NULL,
    factor_id TEXT NOT NULL REFERENCES emission_factors(id),
    factor_value REAL NOT NULL,
    factor_unit TEXT NOT NULL,
    factor_source TEXT NOT NULL,
    factor_version TEXT NOT NULL,
    emissions_kg_co2e REAL NOT NULL,
    emissions_t_co2e REAL NOT NULL,
    formula TEXT NOT NULL,
    source_metric_id TEXT,
    source_evidence_id TEXT,
    status TEXT NOT NULL DEFAULT 'verified',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS questionnaire_items (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    question_code TEXT NOT NULL,       -- e.g. BRSR-P6-E1
    framework TEXT NOT NULL,           -- BRSR, GRI, IFRS S2, ESRS
    pillar TEXT NOT NULL,              -- Environmental, Social, Governance
    question_text TEXT NOT NULL,
    expected_metric_key TEXT DEFAULT '',
    applicability_rule TEXT DEFAULT 'always',
    materiality TEXT DEFAULT 'material',
    answer_text TEXT DEFAULT '',
    numeric_answer REAL,
    answer_unit TEXT DEFAULT '',
    status TEXT NOT NULL,              -- ANSWERED, NOT_DISCLOSED, NOT_APPLICABLE, NON_COMPLIANT, CONFLICT
    compliance_reason TEXT DEFAULT '',
    confidence REAL DEFAULT 0.0,
    primary_evidence_id TEXT,
    supporting_evidence_ids_json TEXT DEFAULT '[]',
    calculation_id TEXT,
    conflict_id TEXT,
    lineage_json TEXT DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conflicts (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    metric_key TEXT NOT NULL,
    question_code TEXT DEFAULT '',
    conflict_type TEXT NOT NULL,       -- value_mismatch, unit_mismatch, period_mismatch, boundary_mismatch, actual_vs_estimated
    facility TEXT DEFAULT '',
    reporting_year TEXT DEFAULT '',
    source_a_metric_id TEXT,
    source_a_evidence_id TEXT,
    source_a_label TEXT NOT NULL,
    source_a_value REAL,
    source_a_unit TEXT DEFAULT '',
    source_b_metric_id TEXT,
    source_b_evidence_id TEXT,
    source_b_label TEXT NOT NULL,
    source_b_value REAL,
    source_b_unit TEXT DEFAULT '',
    variance_pct REAL DEFAULT 0.0,
    description TEXT NOT NULL,
    resolution_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW', -- PENDING_REVIEW, APPROVED_SOURCE_A, APPROVED_SOURCE_B, REJECTED_CLARIFICATION
    resolved_by TEXT DEFAULT '',
    resolution_notes TEXT DEFAULT '',
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS agent_registry (
    agent_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    step_order INTEGER NOT NULL,
    execution_mode TEXT NOT NULL,      -- deterministic, hybrid_llm, orchestrator
    description TEXT NOT NULL,
    input_schema_json TEXT NOT NULL,
    output_schema_json TEXT NOT NULL,
    tools_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_runs (
    run_id TEXT PRIMARY KEY,
    objective TEXT NOT NULL,
    framework TEXT NOT NULL DEFAULT 'BRSR',
    company TEXT DEFAULT '',
    reporting_year TEXT DEFAULT '',
    status TEXT NOT NULL,              -- RUNNING, FAILED, COMPLETED, RESUMED
    current_node TEXT DEFAULT '',
    failed_node TEXT DEFAULT '',
    inject_failure_node TEXT DEFAULT '',
    error_message TEXT DEFAULT '',
    checkpoint_thread_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS agent_executions (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES workflow_runs(run_id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL REFERENCES agent_registry(agent_id),
    status TEXT NOT NULL,              -- PENDING, RUNNING, COMPLETED, FAILED, SKIPPED, RECOVERED
    attempt INTEGER NOT NULL DEFAULT 1,
    latency_ms REAL DEFAULT 0.0,
    tokens_input INTEGER DEFAULT 0,
    tokens_output INTEGER DEFAULT 0,
    estimated_cost_usd REAL DEFAULT 0.0,
    input_summary_json TEXT DEFAULT '{}',
    output_summary_json TEXT DEFAULT '{}',
    error_message TEXT DEFAULT '',
    started_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    actor TEXT NOT NULL,               -- agent:<id> or human:<reviewer>
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
