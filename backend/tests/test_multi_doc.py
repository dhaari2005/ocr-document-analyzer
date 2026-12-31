"""Comprehensive tests for Multi-Document PDF upload, boundary splitting, OCR & Image upload."""

from __future__ import annotations

import io
import json
from unittest.mock import MagicMock, patch

import pymupdf
import pytest
from PIL import Image, ImageDraw

from ai_service.base import GIFT_DEED_SCHEMA, SALE_DEED_SCHEMA
from ai_service.gemini_provider import GeminiProvider
from ai_service.openai_compatible import OpenAICompatibleProvider
from app import create_app
from config import Config
from services.document_splitter import (
    detect_document_boundaries,
    validate_and_normalize_segments,
)


def _make_pdf_bytes(pages_text: list[str], password: str | None = None) -> bytes:
    """Create a real digital PDF containing one text page per string."""
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page(width=595, height=842)
        if text:
            page.insert_text((48, 72), text, fontsize=11)
    if password:
        data = doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw=password,
            owner_pw=password,
        )
    else:
        data = doc.tobytes()
    doc.close()
    return data


def _make_image_bytes(fmt: str = "PNG", size: tuple[int, int] = (500, 200)) -> bytes:
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "SALE DEED DOC NO 123/2024", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _make_scanned_pdf_bytes() -> bytes:
    """Create a mixed PDF: Page 1 digital text, Page 2 embedded image only, Page 3 blank."""
    doc = pymupdf.open()

    # Page 1: digital
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (48, 72),
        "SALE DEED\nDocument No: SD-2024-100\nSeller: Karthik Sundaram\nBuyer: Meenakshi Raman\nSale Amount: Rs. 85,00,000",
        fontsize=11,
    )

    # Page 2: image-only scanned page
    p2 = doc.new_page(width=595, height=842)
    img_bytes = _make_image_bytes("PNG", (600, 800))
    p2.insert_image(pymupdf.Rect(20, 20, 575, 822), stream=img_bytes)

    # Page 3: completely blank page
    doc.new_page(width=595, height=842)

    data = doc.tobytes()
    doc.close()
    return data


def _build_mock_provider(analyze_map: dict[str, dict] | None = None, boundary_docs: list[dict] | None = None):
    """Build a stateful mock AIProvider matching existing interface without mocks in prod code."""
    provider = MagicMock()
    provider.name = "gemini"
    provider.display_name = "Google Gemini API"
    provider.is_configured.return_value = (True, "Ready (model: test-model)")

    seen_analyze_prompts: list[str] = []

    def fake_generate_with_prompt(system_instruction: str, user_prompt: str):
        # Boundary detection prompt
        if "boundary detection" in system_instruction.lower():
            if boundary_docs is not None:
                return json.dumps({"documents": boundary_docs}), "test-model"
            raise RuntimeError("Force heuristic fallback in test")

        # Document analysis prompt — inspect only the actual document text section, not system instructions
        doc_marker = "Complete Extracted Document Text:"
        doc_only = user_prompt.split(doc_marker, 1)[-1] if doc_marker in user_prompt else user_prompt
        seen_analyze_prompts.append(doc_only)
        doc_type = "General Document"
        if analyze_map:
            for needle, payload in analyze_map.items():
                if needle.lower() in doc_only.lower():
                    return json.dumps(payload), "test-model"

        lower_p = doc_only.lower()
        if "sale deed" in lower_p:
            doc_type = "Sale Deed"
            rec = [{"document": "Encumbrance Certificate", "reason": "Verify clear title."}]
        elif "gift deed" in lower_p:
            doc_type = "Gift Deed"
            rec = [{"document": "Patta and Chitta", "reason": "Confirm ownership record."}]
        elif "encumbrance certificate" in lower_p:
            doc_type = "Encumbrance Certificate"
            rec = [{"document": "Sale Deed", "reason": "Verify registered transfer deeds."}]
        elif "property tax receipt" in lower_p:
            doc_type = "Property Tax Receipt"
            rec = [{"document": "Patta", "reason": "Cross-check property owner name."}]
        elif "original suit" in lower_p or "in the high court" in lower_p:
            doc_type = "Court Document"
            rec = [{"document": "Certified Copy of Decree", "reason": "Confirm final legal outcome."}]
        else:
            rec = []

        return json.dumps(
            {
                "detected_document_type": doc_type,
                "document_purpose": f"Purpose of {doc_type}.",
                "complete_text_analysis": f"Independent analysis of {doc_type}.",
                "key_information": {
                    "names_and_parties": [f"Party for {doc_type}"],
                    "dates": ["18/06/2024"],
                    "amounts_and_financial_details": [],
                    "important_clauses": [],
                    "requirements_and_conditions": [],
                    "other_supporting_details": [],
                },
                "required_supporting_documents": [],
                "recommended_supporting_documents": rec,
                "optional_supporting_documents": [],
            }
        ), "test-model"

    def fake_generate_json(cleaned_text: str):
        if "gift deed" in cleaned_text.lower():
            data = {**GIFT_DEED_SCHEMA, "donor_name": "Narayanan", "donee_name": "Lakshmi"}
            return json.dumps(
                {
                    "document_classification": {
                        "detected_document_type": "Gift Deed",
                        "support_status": "Supported Document",
                        "recommended_supported_document": "Gift Deed",
                        "sufficient_evidence": True,
                        "reason": "Full text is a Gift Deed.",
                    },
                    "extracted_data": data,
                }
            ), "test-model"
        data = {**SALE_DEED_SCHEMA, "seller_name": "Karthik", "buyer_name": "Meenakshi", "sale_amount": "Rs. 85,00,000"}
        return json.dumps(
            {
                "document_classification": {
                    "detected_document_type": "Sale Deed",
                    "support_status": "Supported Document",
                    "recommended_supported_document": "Sale Deed",
                    "sufficient_evidence": True,
                    "reason": "Full text is a Sale Deed.",
                },
                "extracted_data": data,
            }
        ), "test-model"

    def fake_ocr(image_bytes: bytes, mime_type: str = "image/png", page_label: str = ""):
        return "SALE DEED\nDocument No: IMG-2024-77\nSeller: Arjun\nBuyer: Divya\nSale Amount: Rs. 50,00,000", "test-vision"

    provider.generate_with_prompt.side_effect = fake_generate_with_prompt
    provider.generate_json.side_effect = fake_generate_json
    provider.extract_text_from_image.side_effect = fake_ocr
    provider._seen_analyze_prompts = seen_analyze_prompts
    return provider


@pytest.fixture
def client(tmp_path):
    app = create_app(
        Config(
            ai_provider="gemini",
            gemini_api_key="test-key",
            flask_debug=False,
            doc_library_dir=str(tmp_path / "doc_library"),
        )
    )
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_upload_capabilities_endpoint(client):
    res = client.get("/api/upload/capabilities")
    assert res.status_code == 200
    body = res.get_json()
    assert ".pdf" in body["supported_extensions"]
    assert ".jpg" in body["supported_extensions"]
    assert ".jpeg" in body["supported_extensions"]
    assert ".png" in body["supported_extensions"]
    assert body["max_upload_mb"] >= 5
    gemini_meta = next(p for p in body["providers"] if p["id"] == "gemini")
    assert gemini_meta["supports_vision_ocr"] is True


def test_multi_document_pdf_5_documents_varying_lengths(client):
    # 9-page PDF containing 5 distinct documents of lengths 3, 1, 2, 2, 1
    pages = [
        # Doc 1: Sale Deed (Pages 1-3)
        "SALE DEED\nIndia Non Judicial e-Stamp\nDocument No: SD-2024-001\nPage 1 of 3\nSeller: Karthik\nBuyer: Meenakshi\nSale Amount: Rs. 85,00,000",
        "Page 2 of 3\nSchedule of Property\nSurvey No: 342/2A\nNorth: 30 ft Road\nSouth: Plot 28\nEast: Plot 26\nWest: Park",
        "Page 3 of 3\nIn Witness Whereof\nWitness 1: Kumar\nSignature of the Vendor\nPossession handed over.",
        # Doc 2: Property Tax Receipt (Page 4)
        "PROPERTY TAX RECEIPT\nReceipt No: TAX-9921\nPage 1 of 1\nAssessment No: 09-123-004\nAmount Paid: Rs. 4,500\nPaid by: Meenakshi",
        # Doc 3: Encumbrance Certificate (Pages 5-6)
        "ENCUMBRANCE CERTIFICATE\nDepartment of Registration\nEC No: EC-2024-550\nPage 1 of 2\nPeriod: 01-01-2010 to 01-06-2024\nSurvey No: 342/2A",
        "Page 2 of 2\nNil Encumbrance entries continued.\nAuthorized Signatory\nSub-Registrar Office",
        # Doc 4: Gift Deed (Pages 7-8)
        "GIFT DEED\nIndia Non Judicial\nDocument No: GD-2024-088\nPage 1 of 2\nDonor: Narayanan\nDonee: Lakshmi\nRelationship: Daughter",
        "Page 2 of 2\nAcceptance clause: Donee accepts gift unconditionally.\nRevocation Clause: Irrevocable.",
        # Doc 5: Court Document (Page 9)
        "IN THE HIGH COURT OF MADRAS\nOriginal Suit No: OS-441/2023\nPage 1 of 1\nJudgment and Decree confirming title.",
    ]
    pdf_bytes = _make_pdf_bytes(pages)
    provider = _build_mock_provider()

    with patch("app.get_provider", return_value=provider):
        res = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(pdf_bytes), "Property_Documents.pdf"), "provider": "gemini"},
            content_type="multipart/form-data",
        )

    assert res.status_code == 200
    body = res.get_json()
    assert body["filename"] == "Property_Documents.pdf"
    assert body["page_count"] == 9
    assert body["detected_document_count"] == 5

    docs = body["documents"]
    assert [d["page_range_label"] for d in docs] == ["1–3", "4", "5–6", "7–8", "9"]
    assert docs[0]["detected_document_type"] == "Sale Deed"
    assert docs[0]["schema_validation"]["matched_schema"] == "Sale Deed"
    assert docs[1]["detected_document_type"] == "Property Tax Receipt"
    assert docs[2]["detected_document_type"] == "Encumbrance Certificate"
    assert docs[3]["detected_document_type"] == "Gift Deed"
    assert docs[3]["schema_validation"]["matched_schema"] == "Gift Deed"
    assert docs[4]["detected_document_type"] == "Court Document"

    # Strict independence check: Doc 2 (Tax Receipt) prompt must NOT contain Doc 1's Sale Amount or Doc 5's Court Suit!
    assert len(provider._seen_analyze_prompts) == 5
    tax_prompt = provider._seen_analyze_prompts[1]
    assert "TAX-9921" in tax_prompt
    assert "SD-2024-001" not in tax_prompt
    assert "OS-441/2023" not in tax_prompt


def test_single_document_multi_page_pdf_not_falsely_split(client):
    pages = [
        "SALE DEED\nDocument No: SD-2024-500\nPage 1 of 3\nSeller: Ravi\nBuyer: Suresh\nSale Amount: Rs. 60,00,000\nPrior Gift Deed reference mentioned.",
        "Page 2 of 3\nSchedule of Property\nSurvey No: 12/1B\nBoundaries: North Road, South Lane",
        "Page 3 of 3\nIn Witness Whereof\nWitnesses signed below\nSignature of the Vendor",
    ]
    pdf_bytes = _make_pdf_bytes(pages)
    provider = _build_mock_provider()

    with patch("app.get_provider", return_value=provider):
        res = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(pdf_bytes), "Single_Sale_Deed.pdf")},
            content_type="multipart/form-data",
        )

    assert res.status_code == 200
    body = res.get_json()
    assert body["page_count"] == 3
    assert body["detected_document_count"] == 1
    assert body["documents"][0]["page_range_label"] == "1–3"
    assert body["documents"][0]["detected_document_type"] == "Sale Deed"


def test_pdf_with_12_documents_has_no_fixed_limit(client):
    pages = [
        f"PROPERTY TAX RECEIPT\nReceipt No: TAX-{1000 + i}\nPage 1 of 1\nAssessment No: A-{i}\nAmount Paid: Rs. {1000 + i * 100}"
        for i in range(12)
    ]
    pdf_bytes = _make_pdf_bytes(pages)
    provider = _build_mock_provider()

    with patch("app.get_provider", return_value=provider):
        res = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(pdf_bytes), "Twelve_Receipts.pdf")},
            content_type="multipart/form-data",
        )

    assert res.status_code == 200
    body = res.get_json()
    assert body["detected_document_count"] == 12
    assert len(body["documents"]) == 12


def test_corrupted_and_password_protected_pdfs(client):
    provider = _build_mock_provider()

    # Corrupted PDF
    with patch("app.get_provider", return_value=provider):
        res_bad = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(b"not a real pdf bytes"), "broken.pdf")},
            content_type="multipart/form-data",
        )
    assert res_bad.status_code == 400
    assert res_bad.get_json()["error_type"] == "corrupted_pdf"

    # Password-protected PDF without password
    enc_bytes = _make_pdf_bytes(["SALE DEED\nDocument No: ENC-1\nSeller: A\nBuyer: B"], password="secret123")
    with patch("app.get_provider", return_value=provider):
        res_locked = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(enc_bytes), "locked.pdf")},
            content_type="multipart/form-data",
        )
    assert res_locked.status_code == 400
    assert res_locked.get_json()["error_type"] == "password_protected"

    # Wrong password
    with patch("app.get_provider", return_value=provider):
        res_wrong = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(enc_bytes), "locked.pdf"), "password": "wrong"},
            content_type="multipart/form-data",
        )
    assert res_wrong.status_code == 400
    assert res_wrong.get_json()["error_type"] == "password_protected"

    # Correct password succeeds!
    with patch("app.get_provider", return_value=provider):
        res_ok = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(enc_bytes), "locked.pdf"), "password": "secret123"},
            content_type="multipart/form-data",
        )
    assert res_ok.status_code == 200
    assert res_ok.get_json()["detected_document_count"] == 1


def test_mixed_content_pdf_digital_scanned_and_blank_page(client):
    pdf_bytes = _make_scanned_pdf_bytes()
    provider = _build_mock_provider(
        boundary_docs=[
            {"start_page": 1, "end_page": 1, "detected_type_hint": "Sale Deed", "confidence": 0.95, "uncertain": False, "reason": "Digital Sale Deed."},
            {"start_page": 2, "end_page": 3, "detected_type_hint": "Sale Deed", "confidence": 0.6, "uncertain": True, "reason": "Scanned page followed by blank page."},
        ]
    )

    with patch("app.get_provider", return_value=provider):
        res = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(pdf_bytes), "Mixed.pdf")},
            content_type="multipart/form-data",
        )

    assert res.status_code == 200
    body = res.get_json()
    assert body["page_count"] == 3
    assert body["digital_page_count"] == 1
    assert body["ocr_page_count"] == 1
    assert body["unreadable_page_count"] == 1
    assert body["detected_document_count"] == 2
    assert any("blank" in w.lower() for w in body["warnings"])
    assert body["documents"][1]["boundary_uncertain"] is True


def test_manual_boundary_correction_reanalyze_endpoint(client):
    provider = _build_mock_provider()
    pages = [
        {"page_number": 1, "text": "SALE DEED Document No: SD-10 Seller: A Buyer: B", "source": "digital", "readable": True, "char_count": 48, "warning": None},
        {"page_number": 2, "text": "ENCUMBRANCE CERTIFICATE EC No: EC-99 Survey 12/1", "source": "digital", "readable": True, "char_count": 48, "warning": None},
        {"page_number": 3, "text": "PROPERTY TAX RECEIPT Receipt No: TR-44 Amount 3200", "source": "digital", "readable": True, "char_count": 50, "warning": None},
    ]
    custom_segments = [
        {"start_page": 1, "end_page": 2, "detected_type_hint": "Sale Deed"},
        {"start_page": 3, "end_page": 3, "detected_type_hint": "Property Tax Receipt"},
    ]

    with patch("app.get_provider", return_value=provider):
        res = client.post(
            "/api/pdf/reanalyze-boundaries",
            json={"pages": pages, "segments": custom_segments, "filename": "Manual.pdf"},
        )

    assert res.status_code == 200
    body = res.get_json()
    assert body["boundary_method"] == "manual"
    assert body["detected_document_count"] == 2
    assert [d["page_range_label"] for d in body["documents"]] == ["1–2", "3"]


def test_boundary_validator_removes_duplicates_overlaps_and_fills_gaps():
    raw = [
        {"start_page": 2, "end_page": 3, "detected_type_hint": "EC", "confidence": 0.9},
        {"start_page": 2, "end_page": 3, "detected_type_hint": "EC Duplicate", "confidence": 0.8},  # duplicate
        {"start_page": 3, "end_page": 4, "detected_type_hint": "Tax Receipt", "confidence": 0.9},  # overlap
        # page 5 missing (trailing gap)
    ]
    segments, warnings = validate_and_normalize_segments(raw, total_pages=5)
    covered = [pn for s in segments for pn in s["page_numbers"]]
    assert covered == [1, 2, 3, 4, 5]  # Exact, gap-free, duplicate-free coverage!
    assert len(warnings) >= 2


def test_image_upload_png_and_jpeg_and_validation(client):
    provider = _build_mock_provider()

    for ext, fmt in ((".png", "PNG"), (".jpg", "JPEG"), (".jpeg", "JPEG")):
        img_bytes = _make_image_bytes(fmt=fmt)
        with patch("app.get_provider", return_value=provider):
            res = client.post(
                "/api/image/analyze",
                data={"file": (io.BytesIO(img_bytes), f"deed{ext}"), "provider": "gemini"},
                content_type="multipart/form-data",
            )
        assert res.status_code == 200
        body = res.get_json()
        assert body["upload_type"] == "image"
        assert body["detected_document_count"] == 1
        assert body["documents"][0]["detected_document_type"] == "Sale Deed"
        assert body["documents"][0]["schema_validation"]["matched_schema"] == "Sale Deed"

    # Unsupported extension
    res_bad_ext = client.post(
        "/api/image/analyze",
        data={"file": (io.BytesIO(b"hello"), "notes.bmp")},
        content_type="multipart/form-data",
    )
    assert res_bad_ext.status_code == 400

    # Corrupted image bytes
    with patch("app.get_provider", return_value=provider):
        res_corrupt = client.post(
            "/api/image/analyze",
            data={"file": (io.BytesIO(b"corrupted image bytes"), "bad.png")},
            content_type="multipart/form-data",
        )
    assert res_corrupt.status_code == 400
    assert res_corrupt.get_json()["error_type"] == "corrupted_image"


def test_per_document_error_isolation(client):
    pages = [
        "SALE DEED\nDocument No: SD-1\nPage 1 of 1\nSeller: A\nBuyer: B\nSale Amount: Rs. 10,00,000",
        "PROPERTY TAX RECEIPT\nReceipt No: TR-2\nPage 1 of 1\nAmount: Rs. 500",
    ]
    pdf_bytes = _make_pdf_bytes(pages)
    provider = _build_mock_provider()

    original_side_effect = provider.generate_with_prompt.side_effect

    def flaky_side_effect(system_instruction: str, user_prompt: str):
        if "TR-2" in user_prompt and "boundary detection" not in system_instruction.lower():
            return "not valid json {{{", "test-model"
        return original_side_effect(system_instruction, user_prompt)

    provider.generate_with_prompt.side_effect = flaky_side_effect

    with patch("app.get_provider", return_value=provider):
        res = client.post(
            "/api/pdf/analyze",
            data={"file": (io.BytesIO(pdf_bytes), "PartialFail.pdf")},
            content_type="multipart/form-data",
        )

    assert res.status_code == 200
    docs = res.get_json()["documents"]
    assert len(docs) == 2
    assert docs[0]["status"] == "analyzed"
    assert docs[1]["status"] == "error"


def test_vision_ocr_provider_payloads():
    img_bytes = _make_image_bytes("PNG", (120, 80))

    # Gemini Vision OCR
    gem = GeminiProvider(Config(gemini_api_key="test-key", gemini_model="gemini-3.5-flash-lite"))
    fake_gem_resp = MagicMock()
    fake_gem_resp.ok = True
    fake_gem_resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": "Extracted Deed Text"}]}}]}
    with patch("ai_service.gemini_provider.requests.post", return_value=fake_gem_resp) as mock_post:
        text, model = gem.extract_text_from_image(img_bytes, "image/png", "Page 1")
    assert text == "Extracted Deed Text"
    assert model == "gemini-3.5-flash-lite"
    parts = mock_post.call_args.kwargs["json"]["contents"][0]["parts"]
    assert parts[1]["inline_data"]["mime_type"] == "image/png"

    # OpenAI-Compatible (Qwen-VL / GPT-4o) Vision OCR
    oai = OpenAICompatibleProvider(Config(openai_api_key="test-key", openai_model="qwen-vl-plus"))
    fake_oai_resp = MagicMock()
    fake_oai_resp.ok = True
    fake_oai_resp.json.return_value = {"choices": [{"message": {"content": "Qwen OCR Text"}}], "model": "qwen-vl-plus"}
    with patch("ai_service.openai_compatible.requests.post", return_value=fake_oai_resp) as mock_oai:
        text, model = oai.extract_text_from_image(img_bytes, "image/jpeg", "Image 1")
    assert text == "Qwen OCR Text"
    assert model == "qwen-vl-plus"
    content = mock_oai.call_args.kwargs["json"]["messages"][0]["content"]
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_splitter_extracts_dates_parties_and_previous_ownership_headings():
    from services.document_splitter import _analyze_page_signals

    pages = [
        {
            "page_number": 1,
            "text": (
                "PREVIOUS OWNERSHIP DOCUMENT\n"
                "Document No: OLD-1998-42\n"
                "Date: 12/04/1998\n"
                "Seller: Ramasamy\n"
                "Buyer: Narayanan\n"
            ),
            "source": "digital",
            "readable": True,
        },
        {
            "page_number": 2,
            "text": (
                "SETTLEMENT DEED\n"
                "Document No: SET-2024-77\n"
                "Date: 18/06/2024\n"
                "Settlor: Narayanan\n"
                "Settlee: Lakshmi\n"
            ),
            "source": "digital",
            "readable": True,
        },
    ]
    sig1 = _analyze_page_signals(pages[0])
    sig2 = _analyze_page_signals(pages[1])
    assert "Previous Ownership Document" in sig1["heading_hits"]
    assert "12/04/1998" in sig1["doc_dates"]
    assert "Ramasamy" in sig1["parties"]
    assert "Settlement Deed" in sig2["heading_hits"]
    assert "18/06/2024" in sig2["doc_dates"]
    assert "Lakshmi" in sig2["parties"]
    result = detect_document_boundaries(pages, provider=None)
    assert len(result["segments"]) == 2
    assert [s["page_range_label"] for s in result["segments"]] == ["1", "2"]
