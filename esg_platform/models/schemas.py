"""Pydantic schemas for the 12 agents, ESG metrics, calculations, compliance, and API."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


class QuestionnaireStatus(str, Enum):
    ANSWERED = "ANSWERED"
    NOT_DISCLOSED = "NOT_DISCLOSED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NON_COMPLIANT = "NON_COMPLIANT"
    CONFLICT = "CONFLICT"


class AgentStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    RECOVERED = "RECOVERED"


class ConflictResolutionStatus(str, Enum):
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED_SOURCE_A = "APPROVED_SOURCE_A"
    APPROVED_SOURCE_B = "APPROVED_SOURCE_B"
    REJECTED_CLARIFICATION = "REJECTED_CLARIFICATION"


class AgentDefinition(BaseModel):
    agent_id: str
    display_name: str
    step_order: int
    execution_mode: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    tools: list[str]


class OrchestratorInput(BaseModel):
    run_id: str
    objective: str
    framework: str = "BRSR"
    document_ids: list[str] = Field(default_factory=list)
    inject_failure_node: str = ""


class OrchestratorOutput(BaseModel):
    run_id: str
    status: str
    selected_agents: list[str]
    checkpoint_thread_id: str


class PlannerInput(BaseModel):
    objective: str
    framework: str
    documents: list[dict[str, Any]]
    question_count: int


class PlannerOutput(BaseModel):
    tasks: list[dict[str, Any]]
    requires_web_research: bool
    target_scopes: list[str]


class ResearchInput(BaseModel):
    framework: str
    objective: str
    available_metrics: list[str] = Field(default_factory=list)


class ResearchOutput(BaseModel):
    required_disclosures: list[str]
    regulatory_references: list[str]
    gap_hypotheses: list[str]


class WebSearchInput(BaseModel):
    queries: list[str]
    enabled: bool = False


class WebSearchOutput(BaseModel):
    status: str
    urls_discovered: list[dict[str, Any]] = Field(default_factory=list)
    reason: str = ""


class WebScrapingInput(BaseModel):
    urls: list[str]
    respect_robots: bool = True
    rate_limit_seconds: float = 1.0


class WebScrapingOutput(BaseModel):
    status: str
    scraped_records: list[dict[str, Any]] = Field(default_factory=list)
    skipped_urls: list[dict[str, str]] = Field(default_factory=list)


class ExtractionInput(BaseModel):
    document_ids: list[str]


class ExtractionOutput(BaseModel):
    chunks_extracted: int
    metrics_extracted: int
    duplicates_detected: int
    documents_processed: list[str]


class MappingInput(BaseModel):
    questions: list[dict[str, Any]]
    metrics: list[dict[str, Any]]
    chunks: list[dict[str, Any]]


class MappingOutput(BaseModel):
    mapped_count: int
    unmapped_count: int
    mapping_methods: dict[str, int]


class RAGInput(BaseModel):
    queries: list[str]
    company_filter: str = ""
    year_filter: str = ""
    facility_filter: str = ""
    top_k: int = 5


class RAGOutput(BaseModel):
    retrieved_sets: int
    primary_hits: int
    secondary_hits: int
    duplicates_filtered: int


class CalculationInput(BaseModel):
    metrics: list[dict[str, Any]]
    company: str = ""
    reporting_year: str = ""


class CalculationOutput(BaseModel):
    calculations_performed: int
    scope1_kg_co2e: float
    scope2_location_kg_co2e: float
    scope2_market_kg_co2e: float
    scope3_kg_co2e: float
    total_kg_co2e: float
    intensity_metrics: dict[str, float]


class ComplianceInput(BaseModel):
    questions: list[dict[str, Any]]
    framework: str


class ComplianceOutput(BaseModel):
    status_counts: dict[str, int]
    evaluated_count: int


class VerificationInput(BaseModel):
    metrics: list[dict[str, Any]]
    questions: list[dict[str, Any]]


class VerificationOutput(BaseModel):
    conflicts_detected: int
    verified_answers: int
    escalations_created: int


class ReportInput(BaseModel):
    run_id: str
    framework: str
    company: str
    reporting_year: str


class ReportOutput(BaseModel):
    report_markdown_path: str
    report_json_path: str
    questionnaire_csv_path: str
    total_questions: int
    evidence_coverage_pct: float


class WorkflowStartRequest(BaseModel):
    objective: str = "Complete BRSR & GHG Scope 1/2/3 assurance workflow with full evidence verification"
    framework: str = "BRSR"
    company: str = ""
    reporting_year: str = "FY2024-25"
    document_ids: list[str] = Field(default_factory=list)
    questionnaire_id: Optional[str] = None
    inject_failure_node: str = ""


class ConflictResolutionRequest(BaseModel):
    resolution_status: ConflictResolutionStatus
    resolved_by: str = "ESG Assurance Reviewer"
    resolution_notes: str = ""
