"""Tests for exporting exact existing displayed results into ONE PDF."""

from __future__ import annotations

import unicodedata
from unittest.mock import patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import create_app
from config import Config


def _pdf_text(pdf_bytes: bytes) -> str:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        raw = "\n".join(doc.load_page(i).get_text("text") for i in range(doc.page_count))
        raw = unicodedata.normalize("NFKC", raw)
        return " ".join(raw.replace("\xa0", " ").replace("\u2010", "-").split())
    finally:
        doc.close()


@pytest.fixture
def client(tmp_path):
    app = create_app(
        Config(
            ai_provider="gemini",
            gemini_api_key="test-key",
            api_reload=False,
            doc_library_dir=str(tmp_path / "lib"),
        )
    )
    with TestClient(app) as c:
        yield c


def test_export_results_pdf_5_docs_exact_ui_fields_no_raw_text_no_ai_calls(client):
    documents = [
        {
            "document_index": i,
            "detected_document_type": dtype,
            "page_range_label": prange,
            "page_count": 2 if "–" in prange else 1,
            "status": "analyzed",
            "boundary_uncertain": False,
            "boundary_reason": f"Detected {dtype} heading.",
            "schema_validation": {"matched_schema": "Sale Deed"} if dtype == "Sale Deed" else None,
            "deed_readable_text": (
                "Document Type: Sale Deed\nSeller Name: திரு. கார்த்திக்\nSale Amount: ₹85,00,000.00"
                if dtype == "Sale Deed"
                else ""
            ),
            "missing_or_unreadable_fields": ["Boundaries"] if dtype == "Sale Deed" else [],
            "raw_text": f"RAW_OCR_SECRET_TOKEN_{i}",
            "traceable_text": f"TRACEABLE_ORIGINAL_PAGE_{i}",
            "cleaned_text": f"CLEANED_ORIGINAL_DEED_TEXT_{i}",
            "extracted_json": {"debug_key": f"SHOULD_NOT_APPEAR_{i}"},
            "analysis": {
                "detected_document_type": dtype,
                "document_purpose": f"Purpose for {dtype}.",
                "complete_text_analysis": f"Final AI analysis displayed for {dtype}.",
                "key_information": {
                    "names_and_parties": [f"Party {i}"],
                    "dates": ["18/06/2024"],
                    "amounts_and_financial_details": ["₹85,00,000.00"] if dtype == "Sale Deed" else [],
                    "important_clauses": ["Transfer clause"],
                    "requirements_and_conditions": [f"Condition {i} required"],
                    "other_supporting_details": [f"Survey {i}/A"],
                },
                "required_supporting_documents": [{"document": "PAN Card", "reason": "Explicitly requested."}],
                "recommended_supporting_documents": [{"document": "Encumbrance Certificate", "reason": "Verify clear title."}],
                "optional_supporting_documents": [{"document": "Tax Receipt", "reason": "Optional verification."}],
            },
        }
        for i, (dtype, prange) in enumerate(
            [
                ("Sale Deed", "1–2"),
                ("Gift Deed", "3"),
                ("Settlement Deed", "4–5"),
                ("Partition Deed", "6"),
                ("Mortgage Deed", "7"),
            ],
            start=1,
        )
    ]

    with patch("app.get_provider") as mock_get_provider:
        res = client.post(
            "/api/export/results-pdf",
            json={"filename": "Property_Documents.pdf", "documents": documents},
        )
        # ZERO new AI calls!
        mock_get_provider.assert_not_called()

    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/pdf")
    assert "attachment" in (res.headers.get("Content-Disposition") or "").lower()
    assert "Property_Documents-analysis-results.pdf" in (res.headers.get("Content-Disposition") or "")
    assert res.content.startswith(b"%PDF")

    doc = pymupdf.open(stream=res.content, filetype="pdf")
    assert doc.page_count >= 5
    doc.close()

    text = _pdf_text(res.content)
    assert "Uploaded File: Property_Documents.pdf" in text
    assert "Detected Documents: 5" in text

    # Exact displayed order & fields present
    positions = []
    for i, dtype in enumerate(("Sale Deed", "Gift Deed", "Settlement Deed", "Partition Deed", "Mortgage Deed"), start=1):
        heading = f"Document {i} {dtype}"
        pos = text.find(heading)
        assert pos != -1, f"Missing heading '{heading}'"
        positions.append(pos)
        assert f"Purpose for {dtype}." in text
        assert f"Final AI analysis displayed for {dtype}." in text
        assert f"Condition {i} required" in text

    assert positions == sorted(positions)
    # Verify EXACT 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 section order for Document 1 (Sale Deed)
    section_markers = [
        "1. Document Type",
        "2. Document Purpose",
        "3. AI Analysis",
        "4. Extracted Information",
        "5. Requirements and Conditions",
        "6. Other Supporting Details",
        "7. Structured Deed Extraction",
        "8. Supporting Documents",
    ]
    doc1_end = positions[1]
    doc1_slice = text[positions[0]:doc1_end]
    marker_positions = [doc1_slice.find(m) for m in section_markers]
    assert all(p != -1 for p in marker_positions), f"Missing section markers: {list(zip(section_markers, marker_positions))}"
    assert marker_positions == sorted(marker_positions), f"Sections out of order: {list(zip(section_markers, marker_positions))}"

    assert "7. Structured Deed Extraction" in text
    assert "85,00,000.00" in text
    assert "Encumbrance Certificate" in text
    assert "PAN Card" in text
    assert "Tax Receipt" in text
    # Strictly NO extra sections beyond the 8 specified!
    assert "Missing or Unreadable Information" not in text
    assert "Warnings for Document" not in text
    assert "Cleaned Document" not in text
    assert "Processed Document" not in text

    # STRICT EXCLUSIONS: no raw OCR, no original deed text, no backend/debug/API fields!
    for i in range(1, 6):
        assert f"RAW_OCR_SECRET_TOKEN_{i}" not in text
        assert f"TRACEABLE_ORIGINAL_PAGE_{i}" not in text
        assert f"CLEANED_ORIGINAL_DEED_TEXT_{i}" not in text
        assert f"SHOULD_NOT_APPEAR_{i}" not in text
    assert "debug_key" not in text
    assert "OCR Cleaning Summary" not in text
    assert "Data Integrity Notice" not in text
    # Strictly NO raw JSON syntax anywhere in exported PDF!
    assert "{" not in text and "}" not in text
    assert "seller_name" not in text
    assert "document_type" not in text
    assert "Seller Name" in text and "Sale Amount" in text


def test_export_results_pdf_rejects_empty_documents(client):
    res = client.post("/api/export/results-pdf", json={"filename": "Empty.pdf", "documents": []})
    assert res.status_code == 400


def test_export_results_pdf_save_to_library_deduplicates(client):
    docs = [
        {
            "document_index": 1,
            "detected_document_type": "Sale Deed",
            "page_range_label": "1–2",
            "page_count": 2,
            "status": "analyzed",
            "deed_readable_text": "Document Type: Sale Deed\nSeller Name: Karthik",
            "analysis": {
                "detected_document_type": "Sale Deed",
                "document_purpose": "Transfer property ownership.",
                "complete_text_analysis": "Valid Sale Deed analysis.",
                "key_information": {"names_and_parties": ["Karthik"]},
                "required_supporting_documents": [],
                "recommended_supporting_documents": [{"document": "EC", "reason": "Verify title."}],
                "optional_supporting_documents": [],
            },
        }
    ]
    r1 = client.post(
        "/api/export/results-pdf",
        json={"filename": "Bundle.pdf", "documents": docs, "save_to_library": True},
    )
    assert r1.status_code == 200
    j1 = r1.json()
    assert j1["saved"] is True and j1["deduplicated"] is False
    doc_id = j1["document"]["id"]
    assert client.get(f"/api/library/documents/{doc_id}/file").status_code == 200
    assert client.get("/api/library/documents").json()["total"] == 1

    # Repeating the exact same save must deduplicate cleanly (still 1 entry!)
    r2 = client.post(
        "/api/export/results-pdf",
        json={"filename": "Bundle.pdf", "documents": docs, "save_to_library": True},
    )
    assert r2.status_code == 200 and r2.json()["deduplicated"] is True
    assert client.get("/api/library/documents").json()["total"] == 1
