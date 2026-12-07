---
title: ESG Evidence Intelligence Platform
emoji: 🌱
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# ESG Evidence Intelligence & Assurance Platform

> **“This system does not just generate ESG answers. It proves where each answer came from, shows how every calculation was made, identifies contradictions, and knows when it cannot safely answer.”**

An autonomous 12-agent ESG sustainability reporting and assurance platform built with **Python, FastAPI, LangGraph (SQLite checkpointing), PyMuPDF, openpyxl, Hybrid BM25 + TF-IDF RAG, SQLite, and Streamlit**.

---

## 1. Core Architectural Pillars

1. **Click-to-Verify Evidence (PDF Bounding-Box Highlighting)**
   - Extracts text blocks and line-level bounding boxes (`[x0, y0, x1, y1]`) from text-based PDFs using PyMuPDF (`pymupdf`), sheet/cell/formula/hidden-sheet coordinates from Excel (`openpyxl`), and paragraph/table references from Word (`.docx`).
   - Clicking any citation renders the exact PDF page with a translucent bounding-box highlight over the cited text.

2. **Deterministic Calculation Engine + Versioned Emission-Factor Registry**
   - LLMs never perform arithmetic. Python converts units (`MWh ↔ kWh`, `kL ↔ L`, `tonnes ↔ kg`) and computes Scope 1, Scope 2 (Location-Based & Market-Based), Scope 3, and Intensity KPIs using a versioned SQLite `emission_factors` table:
     - **India Grid Electricity (Location-Based):** Central Electricity Authority (CEA) CO₂ Baseline Database for the Indian Power Sector, **v20.0 (2024)** — `0.727 kg CO₂e/kWh` (with `v19.0` preserved in registry for historical reproducibility).
     - **Contractual Renewable PPA / I-REC (Market-Based):** GHG Protocol Scope 2 Guidance — `0.0 kg CO₂e/kWh`.
     - **Scope 1 Fuels & Scope 3 Categories:** UK DESNZ / DEFRA 2024 Conversion Factors & IPCC 2006 Guidelines.

3. **Conflict-Aware Verification & 5 Typed Compliance Statuses**
   - Strictly separates missing disclosures from compliance failures:
     - `ANSWERED`: Sufficient supporting evidence exists.
     - `NOT_DISCLOSED`: Required information was not found in available material (never misclassified as non-compliance).
     - `NOT_APPLICABLE`: Documented applicability rule says the disclosure does not apply.
     - `NON_COMPLIANT`: Evidence + applicable rule establish a genuine failure (e.g., `LTIFR > 1.5` or `data_privacy_breaches > 0`).
     - `CONFLICT`: Independent sources disagree (e.g., **Planted Test Fixture**: BRSR PDF reports `100,000 kWh` vs. Utility Ledger Excel reports `120,000 kWh` for Chennai Plant FY2024-25 — 20% variance). Escalates to human review (`APPROVED_SOURCE_A`, `APPROVED_SOURCE_B`, `REJECTED_CLARIFICATION`) and never silently picks a value.

4. **Failure Recovery via LangGraph SQLite Checkpointing**
   - Controlled **Simulate Agent Failure** selector injects an exception inside any chosen agent node, records the failure in SQLite, preserves upstream state in `langgraph_checkpoints.db`, and resumes from the failed checkpoint node on click without re-running completed upstream work.

---

## 2. System Architecture

```mermaid
flowchart LR
    UI["Streamlit Assurance Dashboard (st.navigation)"] --> Core["LangGraph 12-Agent StateGraph"]
    API["FastAPI REST Backend (/workflows, /evidence, /conflicts)"] --> Core
    Core --> Ckpt[("LangGraph SqliteSaver Checkpoints")]
    Core --> DB[("SQLite DB: Documents, Evidence, Factors, Audits")]

    subgraph Pipeline["12 Registered Agents"]
        A1["1. Orchestrator"] --> A2["2. Planner"] --> A3["3. Research"]
        A3 --> A4["4. Web Search"] --> A5["5. Web Scraping"] --> A6["6. Document Extraction"]
        A6 --> A7["7. Hybrid RAG"] --> A8["8. ESG Mapping"] --> A9["9. Verification"]
        A9 --> A10["10. Calculation"] --> A11["11. Compliance"] --> A12["12. Report Generation"]
    end
```

### The 12 Registered Agents

| # | Agent ID | Mode | Responsibility |
| --- | --- | --- | --- |
| 1 | `orchestrator` | Orchestrator | Initializes LangGraph checkpoint state, routing, and failure/resume tracking |
| 2 | `planner` | Deterministic | Inspects uploaded documents, target framework, and creates execution plan |
| 3 | `research` | Hybrid (optional LLM, deterministic fallback) | Identifies required ESG disclosures, boundaries, and gap hypotheses |
| 4 | `web_search` | Deterministic | Discovers permitted external sources (reports offline/disabled state honestly when disabled) |
| 5 | `web_scraping` | Deterministic | Fetches permitted URLs respecting `robots.txt` and rate limits with timestamps |
| 6 | `document_extraction` | Deterministic | Extracts PDF bboxes, Excel merged/hidden/formulas, Word tables, and SHA-256 hashes |
| 7 | `rag` | Deterministic | Hybrid BM25 + TF-IDF cosine retrieval with metadata filters & duplicate suppression |
| 8 | `esg_mapping` | Local TF-IDF + BM25 semantic scoring (no LLM call) | Maps arbitrary questionnaire items to canonical metrics & evidence without fixed templates |
| 9 | `verification` | Deterministic | Cross-source comparison detecting value, unit, period, boundary, and actual-vs-estimated conflicts |
| 10 | `calculation` | Deterministic | Python Scope 1, Scope 2 (location/market), Scope 3, and intensity calculations |
| 11 | `compliance` | Deterministic | Rules engine emitting `ANSWERED`, `NOT_DISCLOSED`, `NOT_APPLICABLE`, `NON_COMPLIANT`, `CONFLICT` |
| 12 | `report_generation` | Deterministic | Renders Markdown assurance report, JSON lineage bundle, and CSV completed questionnaire |

---

## 3. Dataset & Provenance (read this first)

- The **demo/benchmark corpus is synthetic**: `Vardhman Precision Tech Ltd` and `Meridian Auto Components Ltd` are *fictional* companies whose PDF/Excel/Word files are generated by `esg_platform/services/demo_loader.py` and `benchmark/evaluate.py`. The 100 kWh vs 120 kWh electricity discrepancy is a **labelled test fixture**, not a real company finding.
- Because the documents are generated by the same team that wrote the extractors, the scores below show the pipeline is **internally consistent**, not that it generalises. For real-world evidence, upload any public BRSR PDF (e.g. from a company's BSE/NSE filing) in the *Documents* page and inspect the answers and citations yourself; results on such files will be lower and are the honest generalisation estimate.
- Research agent: calls Gemini/Anthropic only if `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` is set (tokens, latency and cost are logged per run); otherwise it records `mode=deterministic_fallback`. Mapping uses local TF-IDF + BM25.

## 3a. Measured Mini-Benchmark Results

Evaluated via `python -m benchmark.evaluate` against **25 hand-labelled ground-truth items** across two corporate BRSR reports (`Vardhman Precision Tech Ltd` with a clearly labelled planted electricity fixture, and `Meridian Auto Components Ltd` with non-compliance thresholds):

| Metric | Measured Result | Scope |
| --- | ---: | --- |
| Extraction Accuracy | **100.0%** (23/23) | Numerical values & units across PDF/Excel/Word |
| Questionnaire Accuracy | **100.0%** (25/25) | Typed compliance status (`ANSWERED`, `CONFLICT`, `NOT_APPLICABLE`, `NOT_DISCLOSED`, `NON_COMPLIANT`) |
| Evidence Coverage | **100.0%** | Disclosed/conflicting items linked to verifiable source coordinates |
| Conflict Detection Rate | **100.0%** | Planted electricity discrepancy (`100,000 kWh` vs `120,000 kWh`) flagged |
| Validation Pass Rate | **100.0%** (25/25) | End-to-end benchmark runtime: ~1.0s |

### Stress Test (`python -m benchmark.stress_test`)

Injects a failure into each of the 12 agents, resumes from the LangGraph checkpoint, then runs repeated sequential and concurrent workflows. Results are written to `benchmark/stress_results.json`.

<!-- STRESS_RESULTS: paste the table printed by the command here -->

### Known Limitations (Reported Honestly)
- **Scanned image-only PDFs:** Requires a local Tesseract binary (`pytesseract`); when absent, pages without embedded text cannot be bounding-box highlighted and are not fabricated.
- **Zero-cost offline default:** External web discovery is disabled by default (`ESG_ENABLE_WEB_TOOLS=false`), and semantic mapping uses local TF-IDF + BM25 scoring unless `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` is configured.

---

## 4. Quick Start (Local)

### Prerequisites
- Python 3.11+

### Setup & Run

```bash
# 1. Install dependencies
python -m pip install -r requirements.txt

# 2. (Optional) Configure environment variables
cp .env.example .env

# 3. Run the automated test suite (13 unit, integration, API, and Streamlit AppTest checks)
python -m pytest -v

# 4. Run the 25-metric benchmark evaluation
python -m benchmark.evaluate

# 5. Launch the Streamlit Dashboard (port 8501)
python -m streamlit run streamlit_app.py

# 6. (Optional) Launch the FastAPI REST Backend (port 8000)
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

### Docker Deployment

```bash
docker compose up --build
```
- Streamlit Dashboard: `http://localhost:8501`
- FastAPI Swagger Docs: `http://localhost:8000/docs`

---

## 5. Project Structure

```text
esg-evidence-platform/
├── .streamlit/config.toml              # Dual-mode dashboard theme
├── api/main.py                         # FastAPI REST endpoints & PDF highlight endpoint
├── app_pages/                          # Streamlit multipage views (st.navigation)
│   ├── overview.py                     # KPIs, demo loader, document upload & repository
│   ├── workflow.py                     # 12-agent execution, failure injection & checkpoint resume
│   ├── questionnaire.py                # Typed compliance table + Click-to-Verify PDF viewer
│   ├── calculator.py                   # Scope 1/2/3 ledger, interactive calculator & factor registry
│   ├── conflicts.py                    # Side-by-side discrepancy cards & human approval queue
│   └── audit_and_benchmark.py          # Audit logs, 12-agent schemas & mini-benchmark runner
├── benchmark/evaluate.py               # 25-metric ground-truth evaluation harness
├── esg_platform/
│   ├── config.py                       # Environment & directory configuration
│   ├── ui_helpers.py                   # Shared DB queries & Streamlit table helpers
│   ├── agents/workflow.py              # 12-agent LangGraph StateGraph + SqliteSaver
│   ├── db/
│   │   ├── schema.sql                  # Full relational SQLite schema
│   │   ├── seed_factors.py             # Versioned CEA/DEFRA/IPCC factors & agent schemas
│   │   └── database.py                 # Session & audit logging helpers
│   ├── models/schemas.py               # Pydantic I/O contracts for all 12 agents & API
│   └── services/
│       ├── document_extractor.py       # PDF bbox, Excel merged/hidden/formula, Word, CSV
│       ├── metric_extractor.py         # Pattern & table metric normalization
│       ├── rag_engine.py               # Hybrid BM25 + TF-IDF retriever + SHA-256 dedup
│       ├── mapping_engine.py           # Semantic template-free questionnaire mapper
│       ├── calculation_engine.py       # Deterministic unit conversion & GHG formulas
│       ├── compliance_engine.py        # 5-status compliance & applicability rules engine
│       ├── verification_engine.py      # Cross-source conflict detector
│       ├── web_research.py             # robots.txt-compliant web search & scraper
│       ├── report_generator.py         # Markdown, JSON lineage, CSV questionnaire exports
│       └── demo_loader.py              # Multi-format demo dataset + planted fixture generator
├── tests/                              # pytest unit, integration, API & AppTest suite
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── streamlit_app.py                    # Main Streamlit multipage entrypoint
```
