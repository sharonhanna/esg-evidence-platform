"""Tests for PDF bounding-box extraction, Excel merged/hidden/formula parsing, Word extraction, and Hybrid RAG."""

from __future__ import annotations

import json
from pathlib import Path

from esg_platform.services.demo_loader import ensure_sample_files_on_disk
from esg_platform.services.document_extractor import (
    extract_docx_chunks,
    extract_excel_chunks,
    extract_pdf_chunks,
    normalize_text_hash,
    parse_questionnaire_file,
    render_pdf_page_with_highlight,
)
from esg_platform.services.rag_engine import HybridRAGEngine


def test_pdf_bbox_and_highlight_rendering() -> None:
    files = ensure_sample_files_on_disk()
    chunks, page_count = extract_pdf_chunks(files["pdf"], "doc_pdf")
    assert page_count == 3
    assert len(chunks) > 10
    elec_chunk = next(c for c in chunks if "100,000 kWh" in c["text"])
    bbox = json.loads(elec_chunk["bbox_json"])
    assert len(bbox) == 4
    png = render_pdf_page_with_highlight(
        files["pdf"], int(elec_chunk["page_number"]), bbox, elec_chunk["text"]
    )
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_excel_merged_hidden_and_formula_extraction() -> None:
    files = ensure_sample_files_on_disk()
    chunks, sheet_count = extract_excel_chunks(files["xlsx"], "doc_xlsx")
    assert sheet_count == 3
    assert any(c["is_hidden_sheet"] == 1 for c in chunks)
    assert any(c.get("formula_text") and "SUM" in c["formula_text"] for c in chunks)


def test_docx_and_questionnaire_parsing() -> None:
    files = ensure_sample_files_on_disk()
    docx_chunks, _ = extract_docx_chunks(files["docx"], "doc_docx")
    assert any("Whistleblower" in c["text"] for c in docx_chunks)
    assert any(c["sheet_name"] == "Table 1" for c in docx_chunks)

    questions = parse_questionnaire_file(files["questionnaire_csv"])
    assert len(questions) == 25
    assert questions[0]["question_code"] == "BRSR-P6-E1"


def test_hybrid_rag_deduplication() -> None:
    c1 = {"id": "1", "text": "Grid Electricity Consumption 100000 kWh Chennai Plant", "normalized_hash": normalize_text_hash("Grid Electricity Consumption 100000 kWh Chennai Plant"), "is_duplicate": 0, "source_tier": "primary", "company": "Vardhman", "reporting_year": "FY2024-25", "facility": "Chennai Plant"}
    c2 = {"id": "2", "text": "Grid Electricity Consumption 100000 kWh Chennai Plant", "normalized_hash": normalize_text_hash("Grid Electricity Consumption 100000 kWh Chennai Plant"), "is_duplicate": 1, "source_tier": "secondary", "company": "Vardhman", "reporting_year": "FY2024-25", "facility": "Chennai Plant"}
    c3 = {"id": "3", "text": "Whistleblower vigil mechanism policy", "normalized_hash": normalize_text_hash("Whistleblower vigil mechanism policy"), "is_duplicate": 0, "source_tier": "primary", "company": "Vardhman", "reporting_year": "FY2024-25", "facility": "Consolidated"}
    rag = HybridRAGEngine([c1, c2, c3])
    assert rag.duplicates_filtered == 1
    hits = rag.retrieve("electricity consumption kWh", top_k=3)
    assert len(hits) >= 1
    assert hits[0]["id"] == "1"
