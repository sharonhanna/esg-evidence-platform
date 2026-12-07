"""Generates realistic multi-format ESG demo files (PDF, Excel with merged/hidden/formulas, Word, CSV)
including a clearly labelled planted discrepancy fixture for conflict-detection verification."""

from __future__ import annotations

import csv
import uuid
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import openpyxl
import pymupdf as fitz
from openpyxl.styles import Font

try:
    from docx import Document as DocxDocument
except (ImportError, OSError):
    DocxDocument = None

from esg_platform.config import DB_PATH, SAMPLE_DATA_DIR, UPLOAD_DIR
from esg_platform.db.database import db_session, rows_to_dicts
from esg_platform.services.default_questionnaire import DEFAULT_BRSR_QUESTIONS
from esg_platform.services.document_extractor import sha256_file, utc_now_iso


def _create_brsr_pdf(path: Path) -> None:
    doc = fitz.open()

    # Page 1: Corporate Profile & Social Metrics
    p1 = doc.new_page(width=595, height=842)
    lines_p1 = [
        ("VARDHMAN PRECISION TECH LTD — BRSR REPORT FY2024-25", 16, True),
        ("Section A: General Disclosures & Organizational Boundary", 12, True),
        ("Company: Vardhman Precision Tech Ltd | Reporting Period: FY2024-25 | Boundary: Operational Control", 10, False),
        ("Annual Revenue (Consolidated Turnover): 1,450 INR Cr in FY2024-25.", 10, False),
        ("Facility Covered: Chennai Plant (Manufacturing) and Bengaluru Campus (R&D).", 10, False),
        ("", 10, False),
        ("Section B / Principle 3: Workforce Wellbeing, Diversity & Safety", 12, True),
        ("Total Permanent Employees (FTE): 2,400 FTE across all Indian locations in FY2024-25.", 10, False),
        ("Women Employees Representation: 34.5 % of total permanent workforce.", 10, False),
        ("Lost Time Injury Frequency Rate (LTIFR): 0.42 per million hours worked (below 1.5 threshold).", 10, False),
        ("Average Training Hours per Employee: 28.5 hours on technical and ESG compliance modules.", 10, False),
        ("CSR Expenditure: 29.4 INR Cr spent on rural water conservation and STEM skilling.", 10, False),
    ]
    y = 60
    for text, size, bold in lines_p1:
        if text:
            p1.insert_text((45, y), text, fontsize=size, fontname="helv" if not bold else "hebo")
        y += 24 if bold else 20

    # Page 2: Principle 6 Energy, Fuel, Water & Waste
    p2 = doc.new_page(width=595, height=842)
    lines_p2 = [
        ("PRINCIPLE 6: ENVIRONMENTAL PERFORMANCE & ENERGY LEDGER", 15, True),
        ("Reporting Period: FY2024-25 | Facility: Chennai Plant", 10, False),
        ("", 10, False),
        ("Energy & Fuel Activity Data (Actual Metered Logs):", 12, True),
        ("Grid Electricity Consumption (Chennai Plant, FY2024-25): 100,000 kWh (actual utility bills).", 10, False),
        ("Renewable Electricity (Solar PPA, Chennai Plant, FY2024-25): 45,000 kWh (verified I-REC).", 10, False),
        ("Diesel Consumption (Stationary DG Sets, Chennai Plant, FY2024-25): 18,500 L.", 10, False),
        ("Natural Gas Consumption (Process Boilers, Chennai Plant, FY2024-25): 12,000 m3.", 10, False),
        ("", 10, False),
        ("Water & Waste Circularity Disclosures:", 12, True),
        ("Total Water Withdrawal (Chennai Plant, FY2024-25): 82,000 kL from municipal & rainwater sources.", 10, False),
        ("Water Recycled and Reused: 31,500 kL via Zero Liquid Discharge (ZLD) ETP plant.", 10, False),
        ("Total Waste Generated (Hazardous & Non-Hazardous): 410 tonnes in FY2024-25.", 10, False),
        ("Waste Recycled or Diverted from Landfill: 345 tonnes through authorized recyclers.", 10, False),
    ]
    y = 60
    for text, size, bold in lines_p2:
        if text:
            p2.insert_text((45, y), text, fontsize=size, fontname="helv" if not bold else "hebo")
        y += 24 if bold else 20

    # Page 3: Scope 3 & Governance
    p3 = doc.new_page(width=595, height=842)
    lines_p3 = [
        ("SCOPE 3 VALUE CHAIN & CLIMATE TARGETS (IFRS S2 / BRSR)", 15, True),
        ("Business Air Travel (Scope 3 Cat 6, FY2024-25): 240,000 pkm across domestic and regional travel.", 10, False),
        ("Road Freight Transport (Scope 3 Cat 4/9, FY2024-25): 180,000 tkm for finished goods dispatch.", 10, False),
        ("GHG Emissions Reduction Target: Net Zero Scope 1 & 2 by 2035; 40% intensity reduction by 2030.", 10, False),
        ("", 10, False),
        ("Governance, Board Oversight & Customer Privacy (Principle 1 & 9):", 12, True),
        ("Independent Directors on Board: 50 % (4 of 8 Board members are independent).", 10, False),
        ("Substantiated Data Privacy Breaches: 0 incidents reported in FY2024-25.", 10, False),
    ]
    y = 60
    for text, size, bold in lines_p3:
        if text:
            p3.insert_text((45, y), text, fontsize=size, fontname="helv" if not bold else "hebo")
        y += 24 if bold else 20

    doc.save(str(path))
    doc.close()


def _create_utility_excel(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Utility_Meters"

    # Merged title row
    ws.merge_cells("A1:F1")
    ws["A1"] = "Vardhman Precision Tech Ltd — Chennai Plant Utility & Fuel Ledger (FY2024-25) [TEST DISCREPANCY FIXTURE]"
    ws["A1"].font = Font(bold=True, size=12)

    headers = ["Facility", "Reporting Period", "Metric", "Quantity", "Unit", "Data Quality"]
    ws.append(headers)

    # Quarterly rows summing to 120,000 kWh (Planted Discrepancy vs BRSR PDF 100,000 kWh)
    rows = [
        ["Chennai Plant", "FY2024-25", "Q1 Grid Electricity Consumption", 28000, "kWh", "actual"],
        ["Chennai Plant", "FY2024-25", "Q2 Grid Electricity Consumption", 31000, "kWh", "actual"],
        ["Chennai Plant", "FY2024-25", "Q3 Grid Electricity Consumption", 29000, "kWh", "actual"],
        ["Chennai Plant", "FY2024-25", "Q4 Grid Electricity Consumption", 32000, "kWh", "actual"],
        ["Chennai Plant", "FY2024-25", "Grid Electricity Consumption Total", "=SUM(D3:D6)", "kWh", "actual"],
        ["Chennai Plant", "FY2024-25", "Diesel Consumption (DG Sets)", 18500, "L", "actual"],
        ["Chennai Plant", "FY2024-25", "Renewable Electricity (Solar PPA)", 45000, "kWh", "actual"],
    ]
    for r in rows:
        ws.append(r)

    # Note: write evaluated value in D7? openpyxl keeps formula string; let's also put explicit total row OR
    # keep formula in D7 AND add a normalized summary sheet so both formula tracking and numeric total work!
    ws_summary = wb.create_sheet("Annual_Summary")
    ws_summary.append(["Facility", "Reporting Period", "Metric", "Value", "Unit", "Data Quality"])
    ws_summary.append(["Chennai Plant", "FY2024-25", "Grid Electricity Consumption (Test Discrepancy Fixture)", 120000, "kWh", "actual"])
    ws_summary.append(["Chennai Plant", "FY2024-25", "Diesel Consumption", 18500, "L", "actual"])

    # Hidden sheet to demonstrate hidden-sheet detection
    ws_hidden = wb.create_sheet("Hidden_Audit_Notes")
    ws_hidden.sheet_state = "hidden"
    ws_hidden.append(["Note ID", "Facility", "Reporting Period", "Audit Observation"])
    ws_hidden.append([
        "AUD-01",
        "Chennai Plant",
        "FY2024-25",
        "Test Fixture Note: Utility meter total is 120,000 kWh vs 100,000 kWh in draft BRSR PDF (20% variance).",
    ])

    wb.save(str(path))
    wb.close()


def _create_governance_docx(path: Path) -> None:
    paragraphs = [
        "Vardhman Precision Tech Ltd — ESG Governance & HR Policy Manual",
        (
            "Whistleblower Policy & Vigil Mechanism: The Board Audit Committee oversees an anonymous, "
            "non-retaliatory whistleblower hotline available to all employees and value-chain partners in FY2024-25."
        ),
        (
            "Human Rights Policy: Vardhman Precision Tech Ltd strictly prohibits child labour, forced labour, "
            "and workplace discrimination, with 100% supplier human-rights screening across operational sites."
        ),
        (
            "Climate Governance & Net Zero Target: The Board Sustainability Committee tracks quarterly progress "
            "toward the Net Zero Scope 1 & 2 by 2035 target."
        ),
    ]
    table_rows = [
        ["Policy / KPI", "Value", "Unit", "Reporting Period"],
        ["Independent Directors", "50", "%", "FY2024-25"],
        ["Data Privacy Breaches", "0", "incidents", "FY2024-25"],
    ]

    if DocxDocument is not None:
        doc = DocxDocument()
        doc.add_heading(paragraphs[0], level=1)
        for p in paragraphs[1:]:
            doc.add_paragraph(p)
        table = doc.add_table(rows=len(table_rows), cols=4)
        for r_idx, row in enumerate(table_rows):
            for c_idx, val in enumerate(row):
                table.rows[r_idx].cells[c_idx].text = val
        doc.save(str(path))
        return

    # Pure-stdlib OpenXML .docx writer when lxml DLL is blocked by OS policy
    p_xml = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    tr_xml = ""
    for row in table_rows:
        tc_xml = "".join(
            f"<w:tc><w:p><w:r><w:t>{escape(val)}</w:t></w:r></w:p></w:tc>" for val in row
        )
        tr_xml += f"<w:tr>{tc_xml}</w:tr>"
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{p_xml}<w:tbl>{tr_xml}</w:tbl></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    with zipfile.ZipFile(str(path), "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", doc_xml)


def _create_sample_questionnaire_csv(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["Code", "Standard", "ESG_Domain", "Disclosure_Prompt", "Applicability_Rule", "Materiality"],
        )
        writer.writeheader()
        for q in DEFAULT_BRSR_QUESTIONS:
            writer.writerow(
                {
                    "Code": q["question_code"],
                    "Standard": q["framework"],
                    "ESG_Domain": q["pillar"],
                    "Disclosure_Prompt": q["question_text"],
                    "Applicability_Rule": q["applicability_rule"],
                    "Materiality": q["materiality"],
                }
            )


def ensure_sample_files_on_disk() -> dict[str, Path]:
    SAMPLE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = SAMPLE_DATA_DIR / "Vardhman_Tech_BRSR_FY2024_25.pdf"
    xlsx_path = SAMPLE_DATA_DIR / "Chennai_Plant_Utility_Ledger_FY2024_25.xlsx"
    docx_path = SAMPLE_DATA_DIR / "Vardhman_Governance_HR_Policy.docx"
    csv_path = SAMPLE_DATA_DIR / "BRSR_GRI_Questionnaire_Sample.csv"

    _create_brsr_pdf(pdf_path)
    _create_utility_excel(xlsx_path)
    _create_governance_docx(docx_path)
    _create_sample_questionnaire_csv(csv_path)

    return {
        "pdf": pdf_path,
        "xlsx": xlsx_path,
        "docx": docx_path,
        "questionnaire_csv": csv_path,
    }


def register_document_in_db(
    file_path: Path,
    file_type: str,
    source_tier: str = "primary",
    company: str = "Vardhman Precision Tech Ltd",
    reporting_year: str = "FY2024-25",
    facility: str = "Chennai Plant",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    target_db = db_path or DB_PATH
    file_hash = sha256_file(file_path)
    with db_session(target_db) as conn:
        existing = conn.execute(
            "SELECT * FROM documents WHERE sha256_hash = ? AND filename = ?",
            (file_hash, file_path.name),
        ).fetchone()
        if existing:
            return dict(existing)

        doc_rec = {
            "id": f"doc_{uuid.uuid4().hex[:10]}",
            "filename": file_path.name,
            "file_type": file_type,
            "file_path": str(file_path),
            "sha256_hash": file_hash,
            "source_tier": source_tier,
            "company": company,
            "reporting_year": reporting_year,
            "facility": facility,
            "page_count": 0,
            "status": "uploaded",
            "uploaded_at": utc_now_iso(),
        }
        conn.execute(
            """
            INSERT INTO documents (
                id, filename, file_type, file_path, sha256_hash, source_tier,
                company, reporting_year, facility, page_count, status, uploaded_at
            ) VALUES (
                :id, :filename, :file_type, :file_path, :sha256_hash, :source_tier,
                :company, :reporting_year, :facility, :page_count, :status, :uploaded_at
            )
            """,
            doc_rec,
        )
        return doc_rec


def load_demo_dataset(db_path: Path | str | None = None) -> dict[str, Any]:
    files = ensure_sample_files_on_disk()
    docs = [
        register_document_in_db(files["pdf"], "pdf", "primary", "Vardhman Precision Tech Ltd", "FY2024-25", "Chennai Plant", db_path),
        register_document_in_db(files["xlsx"], "xlsx", "primary", "Vardhman Precision Tech Ltd", "FY2024-25", "Chennai Plant", db_path),
        register_document_in_db(files["docx"], "docx", "primary", "Vardhman Precision Tech Ltd", "FY2024-25", "Consolidated", db_path),
    ]
    return {"documents": docs, "questionnaire_path": str(files["questionnaire_csv"])}
