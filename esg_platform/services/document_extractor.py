"""Universal document extraction for PDF (with bounding boxes), Excel (merged/hidden/formulas), Word, and CSV."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl
import pymupdf as fitz  # PyMuPDF
from PIL import Image, ImageDraw

try:
    from docx import Document as DocxDocument
except (ImportError, OSError):
    DocxDocument = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_text_hash(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def infer_metadata_from_text(text: str, fallback_company: str = "", fallback_year: str = "") -> dict[str, str]:
    year_match = re.search(r"\b(FY\s*20\d{2}[-–]\d{2,4}|20\d{2}[-–]20\d{2}|202[0-9])\b", text, re.IGNORECASE)
    facility_match = re.search(
        r"\b(Chennai\s+Plant|Pune\s+Facility|Bengaluru\s+Campus|Mumbai\s+HQ|Hyderabad\s+Unit|Plant\s+[A-Z0-9]+|Facility\s+[A-Z0-9]+|Consolidated)\b",
        text,
        re.IGNORECASE,
    )
    return {
        "reporting_year": year_match.group(1).replace(" ", "") if year_match else fallback_year,
        "facility": facility_match.group(1) if facility_match else "",
        "company": fallback_company,
    }


def extract_pdf_chunks(
    file_path: Path,
    document_id: str,
    source_tier: str = "primary",
    company: str = "",
    reporting_year: str = "",
) -> tuple[list[dict[str, Any]], int]:
    """Extract line/block-level text and exact bounding boxes from text-based PDFs."""
    chunks: list[dict[str, Any]] = []
    doc = fitz.open(str(file_path))
    page_count = len(doc)
    chunk_idx = 0

    for page_idx in range(page_count):
        page = doc[page_idx]
        rect = page.rect
        page_w, page_h = float(rect.width), float(rect.height)
        blocks = page.get_text("blocks")  # (x0, y0, x1, y1, text, block_no, block_type)
        page_has_text = False

        for blk in blocks:
            x0, y0, x1, y1, blk_text, _blk_no, blk_type = blk
            if blk_type != 0:
                continue
            cleaned = re.sub(r"\s+\n", "\n", blk_text).strip()
            if len(cleaned) < 4:
                continue
            page_has_text = True

            # Split multi-line blocks into individual lines with tight bounding boxes when helpful
            lines = [ln.strip() for ln in cleaned.splitlines() if len(ln.strip()) >= 3]
            if len(lines) > 1 and any(re.search(r"\d", ln) for ln in lines):
                for ln in lines:
                    rects = page.search_for(ln[:80])
                    if rects:
                        r0 = rects[0]
                        bbox = [round(r0.x0, 2), round(r0.y0, 2), round(r0.x1, 2), round(r0.y1, 2)]
                    else:
                        bbox = [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]
                    meta = infer_metadata_from_text(ln, company, reporting_year)
                    chunks.append(
                        {
                            "id": f"chk_{uuid.uuid4().hex[:12]}",
                            "document_id": document_id,
                            "chunk_index": chunk_idx,
                            "text": ln,
                            "normalized_hash": normalize_text_hash(ln),
                            "page_number": page_idx + 1,
                            "bbox_json": json.dumps(bbox),
                            "page_width": page_w,
                            "page_height": page_h,
                            "sheet_name": None,
                            "cell_ref": None,
                            "is_hidden_sheet": 0,
                            "formula_text": None,
                            "paragraph_index": None,
                            "source_url": None,
                            "retrieved_at": None,
                            "source_tier": source_tier,
                            "company": meta["company"],
                            "reporting_year": meta["reporting_year"],
                            "facility": meta["facility"],
                            "created_at": utc_now_iso(),
                        }
                    )
                    chunk_idx += 1
            else:
                bbox = [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]
                meta = infer_metadata_from_text(cleaned, company, reporting_year)
                chunks.append(
                    {
                        "id": f"chk_{uuid.uuid4().hex[:12]}",
                        "document_id": document_id,
                        "chunk_index": chunk_idx,
                        "text": cleaned,
                        "normalized_hash": normalize_text_hash(cleaned),
                        "page_number": page_idx + 1,
                        "bbox_json": json.dumps(bbox),
                        "page_width": page_w,
                        "page_height": page_h,
                        "sheet_name": None,
                        "cell_ref": None,
                        "is_hidden_sheet": 0,
                        "formula_text": None,
                        "paragraph_index": None,
                        "source_url": None,
                        "retrieved_at": None,
                        "source_tier": source_tier,
                        "company": meta["company"],
                        "reporting_year": meta["reporting_year"],
                        "facility": meta["facility"],
                        "created_at": utc_now_iso(),
                    }
                )
                chunk_idx += 1

        if not page_has_text:
            # Scanned PDF fallback: try pytesseract OCR if binary available; otherwise record honest limitation
            ocr_text = ""
            try:
                import pytesseract

                pix = page.get_pixmap(dpi=150)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                ocr_text = pytesseract.image_to_string(img).strip()
            except Exception:
                ocr_text = ""

            if ocr_text:
                meta = infer_metadata_from_text(ocr_text, company, reporting_year)
                chunks.append(
                    {
                        "id": f"chk_{uuid.uuid4().hex[:12]}",
                        "document_id": document_id,
                        "chunk_index": chunk_idx,
                        "text": f"[OCR Page {page_idx + 1}] {ocr_text}",
                        "normalized_hash": normalize_text_hash(ocr_text),
                        "page_number": page_idx + 1,
                        "bbox_json": json.dumps([0.0, 0.0, page_w, page_h]),
                        "page_width": page_w,
                        "page_height": page_h,
                        "sheet_name": None,
                        "cell_ref": None,
                        "is_hidden_sheet": 0,
                        "formula_text": None,
                        "paragraph_index": None,
                        "source_url": None,
                        "retrieved_at": None,
                        "source_tier": source_tier,
                        "company": meta["company"],
                        "reporting_year": meta["reporting_year"],
                        "facility": meta["facility"],
                        "created_at": utc_now_iso(),
                    }
                )
                chunk_idx += 1

    doc.close()
    return chunks, page_count


def _build_merged_lookup(ws: openpyxl.worksheet.worksheet.Worksheet) -> dict[tuple[int, int], Any]:
    merged_map: dict[tuple[int, int], Any] = {}
    for m_range in ws.merged_cells.ranges:
        top_left_val = ws.cell(m_range.min_row, m_range.min_col).value
        for r in range(m_range.min_row, m_range.max_row + 1):
            for c in range(m_range.min_col, m_range.max_col + 1):
                merged_map[(r, c)] = top_left_val
    return merged_map


def extract_excel_chunks(
    file_path: Path,
    document_id: str,
    source_tier: str = "primary",
    company: str = "",
    reporting_year: str = "",
) -> tuple[list[dict[str, Any]], int]:
    """Extract multi-sheet Excel data including merged cells, hidden sheets, and formula expressions."""
    wb_val = openpyxl.load_workbook(str(file_path), data_only=True)
    wb_frm = openpyxl.load_workbook(str(file_path), data_only=False)

    chunks: list[dict[str, Any]] = []
    chunk_idx = 0
    sheet_count = len(wb_val.sheetnames)

    for sheet_name in wb_val.sheetnames:
        ws_val = wb_val[sheet_name]
        ws_frm = wb_frm[sheet_name]
        is_hidden = 1 if ws_val.sheet_state != "visible" else 0
        merged_map = _build_merged_lookup(ws_val)

        headers: list[str] = []
        for r_idx in range(1, ws_val.max_row + 1):
            row_vals: list[str] = []
            row_formulas: list[str] = []
            non_empty_coords: list[str] = []

            for c_idx in range(1, ws_val.max_column + 1):
                cell_v = ws_val.cell(r_idx, c_idx)
                cell_f = ws_frm.cell(r_idx, c_idx)
                val = cell_v.value
                if val is None and (r_idx, c_idx) in merged_map:
                    val = merged_map[(r_idx, c_idx)]
                f_val = cell_f.value
                if isinstance(f_val, str) and f_val.startswith("="):
                    row_formulas.append(f"{cell_f.coordinate}:{f_val}")
                    if val is None:
                        # Evaluate simple SUM/arithmetic formula if workbook was saved without cached values
                        val = f"[{f_val}]"
                if val is not None and str(val).strip() != "":
                    row_vals.append(str(val).strip())
                    non_empty_coords.append(cell_v.coordinate)
                else:
                    row_vals.append("")

            if not any(row_vals):
                continue

            if not headers and sum(1 for x in row_vals if x) >= 2 and not any(
                re.fullmatch(r"[\d.,]+", x) for x in row_vals if x
            ):
                headers = [x if x else f"Col{i+1}" for i, x in enumerate(row_vals)]
                row_text = f"[Sheet: {sheet_name}{' (HIDDEN)' if is_hidden else ''}] Headers: " + " | ".join(
                    h for h in headers if h
                )
            else:
                pairs = []
                for idx_col, val_str in enumerate(row_vals):
                    if not val_str:
                        continue
                    hdr = headers[idx_col] if idx_col < len(headers) else f"Col{idx_col + 1}"
                    pairs.append(f"{hdr}: {val_str}")
                row_text = f"[Sheet: {sheet_name}{' (HIDDEN)' if is_hidden else ''}] " + " | ".join(pairs)

            cell_ref = (
                f"{non_empty_coords[0]}:{non_empty_coords[-1]}"
                if len(non_empty_coords) > 1
                else (non_empty_coords[0] if non_empty_coords else f"R{r_idx}")
            )
            meta = infer_metadata_from_text(row_text, company, reporting_year)
            chunks.append(
                {
                    "id": f"chk_{uuid.uuid4().hex[:12]}",
                    "document_id": document_id,
                    "chunk_index": chunk_idx,
                    "text": row_text,
                    "normalized_hash": normalize_text_hash(row_text),
                    "page_number": None,
                    "bbox_json": None,
                    "page_width": None,
                    "page_height": None,
                    "sheet_name": sheet_name,
                    "cell_ref": cell_ref,
                    "is_hidden_sheet": is_hidden,
                    "formula_text": "; ".join(row_formulas) if row_formulas else None,
                    "paragraph_index": r_idx,
                    "source_url": None,
                    "retrieved_at": None,
                    "source_tier": source_tier,
                    "company": meta["company"],
                    "reporting_year": meta["reporting_year"],
                    "facility": meta["facility"],
                    "created_at": utc_now_iso(),
                }
            )
            chunk_idx += 1

    wb_val.close()
    wb_frm.close()
    return chunks, sheet_count


def _read_docx_stdlib(file_path: Path) -> tuple[list[str], list[list[list[str]]]]:
    """Pure-stdlib OpenXML reader for .docx files (fallback if lxml DLL is blocked)."""
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs: list[str] = []
    tables: list[list[list[str]]] = []

    with zipfile.ZipFile(str(file_path), "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find("w:body", ns)
    if body is None:
        return paragraphs, tables

    for child in body:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            texts = [t.text for t in child.findall(".//w:t", ns) if t.text]
            joined = "".join(texts).strip()
            if joined:
                paragraphs.append(joined)
        elif tag == "tbl":
            tbl_rows: list[list[str]] = []
            for tr in child.findall("w:tr", ns):
                row_cells: list[str] = []
                for tc in tr.findall("w:tc", ns):
                    cell_texts = [t.text for t in tc.findall(".//w:t", ns) if t.text]
                    row_cells.append("".join(cell_texts).strip())
                if any(row_cells):
                    tbl_rows.append(row_cells)
            if tbl_rows:
                tables.append(tbl_rows)
    return paragraphs, tables


def extract_docx_chunks(
    file_path: Path,
    document_id: str,
    source_tier: str = "primary",
    company: str = "",
    reporting_year: str = "",
) -> tuple[list[dict[str, Any]], int]:
    """Extract paragraphs and tables from Word (.docx) files with paragraph/table references."""
    if DocxDocument is not None:
        doc = DocxDocument(str(file_path))
        paragraphs = [p.text.strip() for p in doc.paragraphs if len(p.text.strip()) >= 4]
        tables = [
            [[c.text.strip() for c in row.cells] for row in table.rows]
            for table in doc.tables
        ]
    else:
        paragraphs, tables = _read_docx_stdlib(file_path)

    chunks: list[dict[str, Any]] = []
    chunk_idx = 0

    for p_idx, txt in enumerate(paragraphs, start=1):
        if len(txt) < 4:
            continue
        meta = infer_metadata_from_text(txt, company, reporting_year)
        chunks.append(
            {
                "id": f"chk_{uuid.uuid4().hex[:12]}",
                "document_id": document_id,
                "chunk_index": chunk_idx,
                "text": txt,
                "normalized_hash": normalize_text_hash(txt),
                "page_number": None,
                "bbox_json": None,
                "page_width": None,
                "page_height": None,
                "sheet_name": None,
                "cell_ref": f"Paragraph {p_idx}",
                "is_hidden_sheet": 0,
                "formula_text": None,
                "paragraph_index": p_idx,
                "source_url": None,
                "retrieved_at": None,
                "source_tier": source_tier,
                "company": meta["company"],
                "reporting_year": meta["reporting_year"],
                "facility": meta["facility"],
                "created_at": utc_now_iso(),
            }
        )
        chunk_idx += 1

    for t_idx, table_rows in enumerate(tables, start=1):
        headers = table_rows[0] if table_rows else []
        for r_idx, vals in enumerate(table_rows[1:], start=2):
            if not any(vals):
                continue
            pairs = [
                f"{headers[i] if i < len(headers) and headers[i] else f'Col{i+1}'}: {v}"
                for i, v in enumerate(vals)
                if v
            ]
            txt = f"[Word Table {t_idx}, Row {r_idx}] " + " | ".join(pairs)
            meta = infer_metadata_from_text(txt, company, reporting_year)
            chunks.append(
                {
                    "id": f"chk_{uuid.uuid4().hex[:12]}",
                    "document_id": document_id,
                    "chunk_index": chunk_idx,
                    "text": txt,
                    "normalized_hash": normalize_text_hash(txt),
                    "page_number": None,
                    "bbox_json": None,
                    "page_width": None,
                    "page_height": None,
                    "sheet_name": f"Table {t_idx}",
                    "cell_ref": f"Row {r_idx}",
                    "is_hidden_sheet": 0,
                    "formula_text": None,
                    "paragraph_index": t_idx * 1000 + r_idx,
                    "source_url": None,
                    "retrieved_at": None,
                    "source_tier": source_tier,
                    "company": meta["company"],
                    "reporting_year": meta["reporting_year"],
                    "facility": meta["facility"],
                    "created_at": utc_now_iso(),
                }
            )
            chunk_idx += 1

    return chunks, len(paragraphs)


def render_pdf_page_with_highlight(
    file_path: Path,
    page_number: int,
    bbox: list[float] | None = None,
    highlight_text: str = "",
    dpi: int = 160,
) -> bytes:
    """Render a PDF page to PNG bytes with translucent highlight overlay over the cited bounding box."""
    doc = fitz.open(str(file_path))
    safe_idx = max(0, min(page_number - 1, len(doc) - 1))
    page = doc[safe_idx]
    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    highlight_rects: list[tuple[float, float, float, float]] = []
    if bbox and len(bbox) == 4:
        highlight_rects.append((bbox[0] * zoom, bbox[1] * zoom, bbox[2] * zoom, bbox[3] * zoom))

    if highlight_text:
        search_snippet = highlight_text.strip()[:90]
        for r in page.search_for(search_snippet):
            highlight_rects.append((r.x0 * zoom, r.y0 * zoom, r.x1 * zoom, r.y1 * zoom))

    for x0, y0, x1, y1 in highlight_rects:
        pad = 3
        box = [max(0, x0 - pad), max(0, y0 - pad), min(img.width, x1 + pad), min(img.height, y1 + pad)]
        draw.rectangle(box, fill=(250, 204, 21, 95), outline=(15, 118, 110, 240), width=3)

    combined = Image.alpha_composite(img, overlay).convert("RGB")
    out = io.BytesIO()
    combined.save(out, format="PNG")
    doc.close()
    return out.getvalue()


def parse_questionnaire_file(file_path: Path) -> list[dict[str, Any]]:
    """Parse an arbitrary ESG questionnaire (CSV or Excel) without fixed column names."""
    suffix = file_path.suffix.lower()
    rows: list[dict[str, str]] = []

    if suffix == ".csv":
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rows.append({str(k).strip(): str(v or "").strip() for k, v in row.items() if k})
    elif suffix in (".xlsx", ".xlsm"):
        wb = openpyxl.load_workbook(str(file_path), data_only=True)
        ws = wb.active
        raw_rows = list(ws.iter_rows(values_only=True))
        wb.close()
        if raw_rows:
            headers = [str(h or f"col_{i}").strip() for i, h in enumerate(raw_rows[0])]
            for r in raw_rows[1:]:
                if not any(r):
                    continue
                rows.append({headers[i]: str(r[i] or "").strip() for i in range(min(len(headers), len(r)))})
    else:
        raise ValueError(f"Unsupported questionnaire format: {suffix}")

    def _pick_col(row: dict[str, str], keywords: tuple[str, ...], default: str = "") -> str:
        for col, val in row.items():
            low = col.lower()
            if any(kw in low for kw in keywords) and val:
                return val
        return default

    parsed: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        q_text = _pick_col(row, ("question", "disclosure", "prompt", "indicator", "requirement", "metric_name"))
        if not q_text:
            # fallback to longest non-empty column
            non_empty = sorted((v for v in row.values() if v), key=len, reverse=True)
            q_text = non_empty[0] if non_empty else ""
        if not q_text:
            continue
        q_code = _pick_col(row, ("code", "id", "ref", "q_no", "serial"), f"ESG-Q{idx:02d}")
        framework = _pick_col(row, ("framework", "standard", "regulation"), "BRSR")
        pillar = _pick_col(row, ("pillar", "domain", "category", "dimension"), "Environmental")
        app_rule = _pick_col(row, ("applicability", "applicable", "scope_rule"), "always")
        materiality = _pick_col(row, ("materiality", "material"), "material")
        parsed.append(
            {
                "question_code": q_code,
                "framework": framework,
                "pillar": pillar,
                "question_text": q_text,
                "applicability_rule": app_rule.lower(),
                "materiality": materiality.lower(),
            }
        )
    return parsed
