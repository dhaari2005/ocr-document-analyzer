"""Tests for generating a SEPARATE AI-processed PDF per detected document (1, 3, 5, 10, N)."""

from __future__ import annotations

import io
import json
import unicodedata
from unittest.mock import MagicMock, patch

import pymupdf
import pytest

from ai_service.base import GIFT_DEED_SCHEMA, SALE_DEED_SCHEMA
from app import create_app
from config import Config
from services.doc_library import (
    build_individual_pdf_filename,
    generate_and_save_individual_pdfs,
    resolve_library_file_path,
    resolve_original_pdf_path,
)
from services.processed_pdf_generator import generate_individual_result_pdf_bytes


def _make_pdf(pages_text: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page(width=595, height=842)
        page.insert_text((48, 72), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _extract_pdf_full_text(pdf_bytes: bytes) -> str:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        raw = "\n".join(doc.load_page(i).get_text("text") for i in range(doc.page_count))
        raw = unicodedata.normalize("NFKC", raw)
        return " ".join(raw.replace("\xa0", " ").replace("\u2010", "-").split())
    finally:
        doc.close()


def _mock_provider_for_5_deeds(fail_doc_needle: str | None = None):
    provider = MagicMock()
    provider.name = "gemini"
    provider.display_name = "Google Gemini API"
    provider.is_configured.return_value = (True, "Ready (model: test)")

    def fake_gen(sys_inst: str, user_prompt: str):
        if "boundary detection" in sys_inst.lower():
            return json.dumps(
                {
                    "documents": [
                        {"start_page": 1, "end_page": 2, "detected_type_hint": "Sale Deed", "confidence": 0.95, "uncertain": False, "reason": "Sale Deed"},
                        {"start_page": 3, "end_page": 3, "detected_type_hint": "Gift Deed", "confidence": 0.95, "uncertain": False, "reason": "Gift Deed"},
                        {"start_page": 4, "end_page": 5, "detected_type_hint": "Settlement Deed", "confidence": 0.95, "uncertain": False, "reason": "Settlement Deed"},
                        {"start_page": 6, "end_page": 6, "detected_type_hint": "Partition Deed", "confidence": 0.95, "uncertain": False, "reason": "Partition Deed"},
                        {"start_page": 7, "end_page": 7, "detected_type_hint": "Mortgage Deed", "confidence": 0.95, "uncertain": False, "reason": "Mortgage Deed"},
                    ]
                }
            ), "test-model"

        doc_text = user_prompt.split("Complete Extracted Document Text:", 1)[-1].lower()
        if fail_doc_needle and fail_doc_needle.lower() in doc_text:
            return "invalid json {{{", "test-model"

        for needle, dtype in (
            ("sale deed", "Sale Deed"),
            ("gift deed", "Gift Deed"),
            ("settlement deed", "Settlement Deed"),
            ("partition deed", "Partition Deed"),
            ("mortgage deed", "Mortgage Deed"),
        ):
            if needle in doc_text:
                return json.dumps(
                    {
                        "detected_document_type": dtype,
                        "document_purpose": f"Purpose of {dtype}.",
                        "complete_text_analysis": f"Independent AI analysis of {dtype}.",
                        "key_information": {
                            "names_and_parties": [f"Party for {dtype}"],
                            "dates": ["18/06/2024"],
                            "amounts_and_financial_details": ["INR 18,50,000"] if dtype == "Sale Deed" else [],
                            "important_clauses": ["Transfer clause"],
                            "requirements_and_conditions": ["Stamp duty paid"],
                            "other_supporting_details": ["Survey No: 10/1"],
                        },
                        "required_supporting_documents": [],
                        "recommended_supporting_documents": [{"document": "Encumbrance Certificate", "reason": "Verify title."}],
                        "optional_supporting_documents": [],
                    }
                ), "test-model"
        raise AssertionError(f"Unexpected doc text: {doc_text[:120]}")

    def fake_json(cleaned_text: str):
        if "gift deed" in cleaned_text.lower():
            return json.dumps(
                {
                    "document_classification": {
                        "detected_document_type": "Gift Deed",
                        "support_status": "Supported Document",
                        "recommended_supported_document": "Gift Deed",
                        "sufficient_evidence": True,
                        "reason": "Gift deed.",
                    },
                    "extracted_data": {**GIFT_DEED_SCHEMA, "donor_name": "Narayanan", "donee_name": "Lakshmi"},
                }
            ), "test-model"
        return json.dumps(
            {
                "document_classification": {
                    "detected_document_type": "Sale Deed",
                    "support_status": "Supported Document",
                    "recommended_supported_document": "Sale Deed",
                    "sufficient_evidence": True,
                    "reason": "Sale deed.",
                },
                "extracted_data": {
                    **SALE_DEED_SCHEMA,
                    "seller_name": "Mr. Aravind Kumar",
                    "buyer_name": "Ms. Meena Raj",
                    "document_number": "TEST/SALE/2026/001",
                    "sale_amount": "INR 18,50,000",
                },
            }
        ), "test-model"

    provider.generate_with_prompt.side_effect = fake_gen
    provider.generate_json.side_effect = fake_json
    return provider


@pytest.fixture
def lib_client(tmp_path):
    lib_dir = tmp_path / "doc_library"
    app = create_app(
        Config(
            ai_provider="gemini",
            gemini_api_key="test-key",
            flask_debug=False,
            doc_library_dir=str(lib_dir),
        )
    )
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c, lib_dir


def test_build_individual_pdf_filename_handles_duplicates_and_unknowns():
    used: set[str] = set()
    assert build_individual_pdf_filename("Sale Deed", 1, used) == "Sale_Deed.pdf"
    assert build_individual_pdf_filename("Sale Deed", 2, used) == "Sale_Deed_2.pdf"
    assert build_individual_pdf_filename("Unknown Document", 3, used) == "Document_3.pdf"
    assert build_individual_pdf_filename("Patta & Chitta", 4, used) == "Patta_Chitta.pdf"


def test_5_documents_generate_5_separate_individual_pdfs_in_doc_library(lib_client):
    client, lib_dir = lib_client
    pdf_bytes = _make_pdf([
        "For Official Use Only\nPage 1 of 2\nSALE DEED\nDocument No: SD-1\nSeller: Aravind\nBuyer: Meena\nUniqueToken: ALPHA-1",
        "Page 2 of 2\nSchedule of Property for Sale Deed\nSurvey No: 10/1\nUniqueToken: ALPHA-2",
        "GIFT DEED\nDocument No: GD-2\nDonor: Narayanan\nDonee: Lakshmi\nUniqueToken: BETA-1",
        "SETTLEMENT DEED\nDocument No: SET-3\nSettlor: Kumar\nUniqueToken: GAMMA-1",
        "Settlement Schedule Page\nSurvey No: 22/4\nUniqueToken: GAMMA-2",
        "PARTITION DEED\nDocument No: PART-4\nParties: A and B\nUniqueToken: DELTA-1",
        "MORTGAGE DEED\nDocument No: MORT-5\nMortgagor: X\nUniqueToken: EPSILON-1",
    ])
    provider = _mock_provider_for_5_deeds()

    with patch("app.get_provider", return_value=provider):
        res = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(pdf_bytes), "Property_Documents.pdf"), "provider": "gemini"},
            content_type="multipart/form-data",
        )

    assert res.status_code == 200
    body = res.get_json()
    assert body["detected_document_count"] == 5
    assert body["consolidated_document"] is None
    assert body["library_all_saved"] is True
    # CRITICAL: EXACTLY 5 separate individual PDFs!
    assert body["library_saved_count"] == 5
    assert body["library_failed_count"] == 0

    lib_docs = body["library_documents"]
    assert [d["filename"] for d in lib_docs] == [
        "Sale_Deed.pdf",
        "Gift_Deed.pdf",
        "Settlement_Deed.pdf",
        "Partition_Deed.pdf",
        "Mortgage_Deed.pdf",
    ]
    assert all(d["is_consolidated"] is False for d in lib_docs)
    assert all(d["is_ai_processed"] is True for d in lib_docs)
    assert all(d["content_kind"] == "individual_analysis_pdf" for d in lib_docs)
    assert all(d["original_pdf_name"] == "Property_Documents.pdf" for d in lib_docs)

    # Verify Sale_Deed.pdf contains ONLY Sale Deed's 8 readable sections (NO raw JSON, NO other docs!)
    sale_path, _ = resolve_library_file_path(lib_docs[0]["id"], base_dir=lib_dir)
    sale_text = _extract_pdf_full_text(sale_path.read_bytes())
    markers = [
        "1. Document Type",
        "2. Document Purpose",
        "3. AI Analysis",
        "4. Extracted Information",
        "5. Requirements and Conditions",
        "6. Other Supporting Details",
        "7. Structured Deed Extraction",
        "8. Supporting Documents",
    ]
    pos = [sale_text.find(m) for m in markers]
    assert all(p != -1 for p in pos) and pos == sorted(pos)
    assert "Mr. Aravind Kumar" in sale_text
    assert "TEST/SALE/2026/001" in sale_text
    assert "INR 18,50,000" in sale_text
    assert "Encumbrance Certificate" in sale_text
    # Strictly NO raw JSON, NO original tokens, NO other document leakage, NO extra sections
    for bad in ("{", "}", "seller_name", "ALPHA-1", "ALPHA-2", "BETA-1", "GAMMA-1", "Gift Deed", "Mortgage Deed", "Cleaned Document", "Processed Document"):
        assert bad not in sale_text, f"Unexpected text '{bad}' found in Sale_Deed.pdf"

    # Verify Gift_Deed.pdf contains ONLY Gift Deed's output
    gift_path, _ = resolve_library_file_path(lib_docs[1]["id"], base_dir=lib_dir)
    gift_text = _extract_pdf_full_text(gift_path.read_bytes())
    assert "Independent AI analysis of Gift Deed." in gift_text
    assert "Narayanan" in gift_text and "Lakshmi" in gift_text
    assert "Mr. Aravind Kumar" not in gift_text
    assert "{" not in gift_text and "}" not in gift_text

    # Original uploaded PDF preserved separately byte-for-byte
    orig_sha = lib_docs[0]["original_pdf_sha256"]
    orig_path, orig_name = resolve_original_pdf_path(orig_sha, base_dir=lib_dir)
    assert orig_name == "Property_Documents.pdf"
    assert orig_path.read_bytes() == pdf_bytes
    assert client.get(f"/api/library/originals/{orig_sha}/file").data == pdf_bytes

    # Doc Library has EXACTLY 5 entries
    assert client.get("/api/library/documents").get_json()["total"] == 5

    # Inline view & attachment download work independently
    gift_id = lib_docs[1]["id"]
    assert client.get(f"/api/library/documents/{gift_id}/file").mimetype == "application/pdf"
    r_dl = client.get(f"/api/library/documents/{gift_id}/file?download=1")
    assert "attachment" in (r_dl.headers.get("Content-Disposition") or "").lower()
    assert "Gift_Deed.pdf" in (r_dl.headers.get("Content-Disposition") or "")

    # Deduplication: re-uploading exact same PDF keeps total == 5 (never 10!)
    with patch("app.get_provider", return_value=provider):
        res2 = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(pdf_bytes), "Property_Documents.pdf"), "provider": "gemini"},
            content_type="multipart/form-data",
        )
    assert res2.status_code == 200
    assert client.get("/api/library/documents").get_json()["total"] == 5
    assert all(d.get("deduplicated") is True for d in res2.get_json()["library_documents"])

    # Deleting 1 leaves 4 AND keeps original PDF referenced by remaining 4!
    assert client.delete(f"/api/library/documents/{gift_id}").status_code == 200
    assert client.get("/api/library/documents").get_json()["total"] == 4
    assert client.get(f"/api/library/originals/{orig_sha}/file").status_code == 200


@pytest.mark.parametrize("count", [1, 3, 5, 10])
def test_dynamic_document_counts_generate_exact_matching_pdf_count(tmp_path, count):
    pdf_bytes = _make_pdf([f"Document {i}" for i in range(1, count + 1)])
    analyzed_docs = [
        {
            "document_index": i,
            "detected_document_type": f"Sale Deed" if i % 2 == 1 else "Gift Deed",
            "page_numbers": [i],
            "page_range_label": str(i),
            "page_count": 1,
            "status": "analyzed",
            "analysis": {
                "detected_document_type": "Sale Deed" if i % 2 == 1 else "Gift Deed",
                "document_purpose": f"Purpose {i}",
                "complete_text_analysis": f"Analysis {i}",
                "key_information": {"names_and_parties": [f"Party {i}"]},
                "required_supporting_documents": [],
                "recommended_supporting_documents": [],
                "optional_supporting_documents": [],
            },
        }
        for i in range(1, count + 1)
    ]
    res = generate_and_save_individual_pdfs(
        pdf_bytes,
        f"Bundle_{count}.pdf",
        analyzed_docs,
        base_dir=tmp_path / f"lib_{count}",
    )
    assert res["all_saved"] is True
    assert res["saved_count"] == count
    assert res["failed_count"] == 0
    filenames = [d["filename"] for d in res["saved_documents"]]
    assert len(set(filenames)) == count


def test_individual_pdf_supports_tamil_and_rupee_unicode():
    doc = {
        "document_index": 1,
        "detected_document_type": "Sale Deed",
        "page_range_label": "1–2",
        "page_count": 2,
        "status": "analyzed",
        "deed_readable_text": "Document Type: Sale Deed\nSeller Name: திரு. கார்த்திக்\nSale Amount: ₹85,00,000.00",
        "analysis": {
            "detected_document_type": "Sale Deed",
            "document_purpose": "Sale transfer.",
            "complete_text_analysis": "Full analysis.",
            "key_information": {"names_and_parties": ["Karthik"]},
            "required_supporting_documents": [],
            "recommended_supporting_documents": [{"document": "EC", "reason": "Verify title."}],
            "optional_supporting_documents": [],
        },
    }
    pdf_bytes = generate_individual_result_pdf_bytes(doc, original_filename="Tamil_Bundle.pdf")
    assert pdf_bytes.startswith(b"%PDF")
    full_text = _extract_pdf_full_text(pdf_bytes)
    assert "85,00,000.00" in full_text
    assert "7. Structured Deed Extraction" in full_text
    assert "{" not in full_text and "}" not in full_text


def test_individual_pdf_empty_docs_reports_failure(tmp_path):
    res = generate_and_save_individual_pdfs(b"%PDF-1.4", "empty.pdf", [], base_dir=tmp_path / "lib")
    assert res["all_saved"] is False
    assert res["saved_count"] == 0
    assert res["failed_count"] == 1
