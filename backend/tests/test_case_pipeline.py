"""Tests for the case-based raw OCR text pipeline, AI extraction, storage and API."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from ai_service.base import AIProviderError
from ai_service.gemini_provider import GeminiProvider
from app import create_app
from config import DEFAULT_GEMINI_MODEL, Config
from services.case_pipeline import CaseInputError, decode_raw_text_bytes
from services.document_extractor import (
    detect_document_type_hint,
    extract_document_json,
    normalize_document_type,
    normalize_extracted_document,
)
from services.document_summarizer import summarize_ocr_text


def _long_multi_block_document() -> str:
    facts_page_1 = [
        "SALE DEED",
        "Document No: DOC-2024-4512 dated 18/06/2024",
        "Seller Name: Karthik Subramanian, Buyer Name: Meena Rajesh",
        "Survey Number: 342/2A, Property Extent: 2400 sq.ft., Village: Velachery",
    ]
    facts_page_2 = [
        "Registration Date: 18/06/2024 at Chennai Joint Sub Registrar Office",
        "Sale Amount: Rs. 85,00,000",
        "Boundaries: North: 30 ft Road; South: Plot 28; East: Canal; West: School",
        "விற்பனைப் பத்திரம் - ஆவண எண் DOC-2024-4512 - தேதி 18/06/2024 - தொகை ரூ. 85,00,000",
    ]
    filler_topics = [
        "the recitals recorded hereinabove form an integral part of this arrangement",
        "all prior discussions and understandings stand superseded by the present instrument",
        "each page has been initialed by the executants and the identifying witnesses",
        "the schedule property is free from all encumbrances unless expressly noted otherwise",
        "possession of the scheduled property has been handed over on the date of execution",
    ]
    pages: list[str] = []
    for page in range(1, 11):
        lines = [f"--- Page {page} ---", f"Section {page}"]
        if page == 1:
            lines.extend(facts_page_1)
        elif page == 2:
            lines.extend(facts_page_2)
        for topic_idx, topic in enumerate(filler_topics):
            lines.append(
                f"In clause {page}.{topic_idx + 1} the parties confirm that {topic} "
                f"and that this paragraph {page}-{topic_idx + 1} is recorded solely for "
                "general procedural clarity without altering the principal covenants of "
                "this instrument or the rights of the concerned families."
            )
        pages.append("\n".join(lines))
    return "\n\n".join(pages)


# ---------------------------------------------------------------------------
# No-AI block summarizer
# ---------------------------------------------------------------------------


def test_summarizer_reduces_text_and_keeps_key_facts():
    text = _long_multi_block_document()
    result = summarize_ocr_text(text)
    summary = result["summary_text"]
    stats = result["stats"]

    assert stats["original_char_count"] == len(text)
    assert stats["summary_char_count"] == len(summary)
    assert stats["summary_char_count"] < stats["original_char_count"]
    assert stats["reduction_percent"] > 0
    assert stats["block_count"] >= 2

    for fact in (
        "DOC-2024-4512",
        "18/06/2024",
        "Karthik Subramanian",
        "Meena Rajesh",
        "342/2A",
        "85,00,000",
        "விற்பனைப் பத்திரம்",
    ):
        assert fact in summary

    assert "--- Page 1 ---" not in summary
    assert summarize_ocr_text(text)["summary_text"] == summary


def test_summarizer_keeps_short_documents_and_removes_duplicate_lines():
    text = "Patta No: 123\nOwner: Ravi\nVillage: Salem\nVillage: Salem"
    result = summarize_ocr_text(text)
    assert result["summary_text"] == "Patta No: 123\nOwner: Ravi\nVillage: Salem"


def test_summarizer_respects_max_chars_and_handles_empty_text():
    text = _long_multi_block_document()
    result = summarize_ocr_text(text, target_ratio=0.8, max_chars=600, min_chars=100)
    assert len(result["summary_text"]) <= 600
    assert result["stats"]["target_char_count"] <= 600

    empty = summarize_ocr_text("   \n\t ")
    assert empty["summary_text"] == ""
    assert empty["stats"]["original_char_count"] == 0


# ---------------------------------------------------------------------------
# Document type detection and normalized extraction
# ---------------------------------------------------------------------------


def test_document_type_normalization_and_hint_detection():
    assert normalize_document_type("விற்பனைப் பத்திரம்") == "Sale Deed"
    assert normalize_document_type("patta chitta") == "Patta and Chitta"
    assert normalize_document_type("Rental Agreement") == "Lease / Rental Agreement"
    assert normalize_document_type("EC") == "Encumbrance Certificate"
    assert normalize_document_type("Something Weird") == "Other"
    assert normalize_document_type(None) == "Other"

    assert detect_document_type_hint("SALE DEED\nThis sale deed transfers the property.") == "Sale Deed"
    assert detect_document_type_hint("Patta\nPatta No: 123/4\nOwner: Ravi\nVillage: Salem") == "Patta"
    assert detect_document_type_hint("") == "Other"


def test_normalize_extracted_document_maps_aliases_and_keeps_summary():
    raw = {
        "document_type": "விற்பனைப் பத்திரம்",
        "title": "Absolute Sale Deed",
        "doc_no": "DOC-1",
        "date_of_registration": "01/02/2024",
        "current_owner": "Ravi",
        "seller_name": "Kumar",
        "buyer_name": "Anita",
        "sale_amount": "₹5,00,000",
        "property_location": "Madurai",
        "survey_number": "12/3",
        "property_extent": "1 acre",
        "boundaries": {"North": "Road", "South": "River"},
        "document_summary": "A sale of land.",
        "remarks": "Original document verified.",
        "custom_note": "keep me",
    }
    doc = normalize_extracted_document(raw, fallback_type_hint="Other")

    assert doc["document_type"] == "Sale Deed"
    assert doc["document_title"] == "Absolute Sale Deed"
    assert doc["document_number"] == "DOC-1"
    assert doc["registration_date"] == "01/02/2024"
    assert doc["owner_name"] == "Ravi"
    assert {"name": "Kumar", "role": "Seller", "details": None} in doc["parties"]
    assert {"name": "Anita", "role": "Buyer", "details": None} in doc["parties"]
    assert doc["property"]["location"] == "Madurai"
    assert doc["property"]["survey_number"] == "12/3"
    assert doc["property"]["extent"] == "1 acre"
    assert doc["property"]["boundaries"] == {"north": "Road", "south": "River"}
    assert doc["amounts"] == [{"label": "Sale Amount", "value": "₹5,00,000"}]
    assert doc["summary"] == "A sale of land."
    assert doc["other_details"]["custom_note"] == "keep me"
    assert doc["other_details"]["remarks"] == "Original document verified."


def test_extract_document_json_runs_single_ai_call_and_parses_fenced_json():
    fake_provider = MagicMock()
    fake_provider.generate_with_prompt.return_value = (
        '```json\n{"document_type": "Patta", "owner_name": "Ravi", '
        '"patta_number": "123/4", "property": {"village": "Salem"}, '
        '"summary": "Patta record."}\n```',
        "test-model",
    )
    result = extract_document_json(
        "Patta No: 123/4\nOwner: Ravi\nVillage: Salem",
        fake_provider,
        filename="patta.txt",
        type_hint="Patta",
    )

    doc = result["document"]
    assert result["model"] == "test-model"
    assert doc["document_type"] == "Patta"
    assert doc["owner_name"] == "Ravi"
    assert doc["property"]["village"] == "Salem"
    assert doc["property"]["patta_number"] == "123/4"
    assert doc["summary"] == "Patta record."
    assert fake_provider.generate_with_prompt.call_count == 1
    _system_instruction, user_prompt = fake_provider.generate_with_prompt.call_args.args
    assert "Patta No: 123/4" in user_prompt
    assert "patta.txt" in user_prompt
    assert "Detected document type hint (verify against the full text): Patta" in user_prompt


# ---------------------------------------------------------------------------
# Case pipeline API tests
# ---------------------------------------------------------------------------


@pytest.fixture
def case_client(tmp_path):
    cfg = Config(
        ai_provider="gemini",
        gemini_api_key="",
        openai_api_key="",
        ai_api_url="",
        api_reload=False,
        case_db_path=str(tmp_path / "cases.db"),
        multi_doc_max_workers=1,
    )
    with TestClient(create_app(cfg)) as client:
        yield client


def _fake_provider(handler=None, *, configured: bool = True) -> MagicMock:
    provider = MagicMock()
    provider.name = "gemini"
    provider.display_name = "Google Gemini API"
    provider.required_env = ["GEMINI_API_KEY"]
    provider.is_configured.return_value = (
        configured,
        "Ready" if configured else "Missing configuration.",
    )
    if handler is not None:
        provider.generate_with_prompt.side_effect = handler
    else:
        provider.generate_with_prompt.return_value = (
            json.dumps({"document_type": "Sale Deed", "summary": "Sale deed."}),
            "test-model",
        )
    return provider


def _dispatch_ai(_system_instruction: str, user_prompt: str):
    if "Source file name: patta.txt" in user_prompt:
        return (
            json.dumps(
                {
                    "document_type": "Patta",
                    "document_title": "Patta Passbook",
                    "document_number": "P-123",
                    "owner_name": "Ravi",
                    "property": {"patta_number": "P-123", "village": "Salem"},
                    "summary": "Patta record for Ravi.",
                }
            ),
            "test-model",
        )
    return (
        json.dumps(
            {
                "document_type": "Sale Deed",
                "document_title": "Sale Deed",
                "document_number": "DOC-2024-4512",
                "registration_date": "18/06/2024",
                "owner_name": "Meena Rajesh",
                "parties": [
                    {"name": "Karthik", "role": "Seller", "details": None},
                    {"name": "Meena Rajesh", "role": "Buyer", "details": None},
                ],
                "property": {
                    "survey_number": "342/2A",
                    "extent": "2400 sq.ft.",
                    "location": "Chennai",
                },
                "amounts": [{"label": "Sale Amount", "value": "₹85,00,000"}],
                "summary": "Sale of land at Chennai.",
            }
        ),
        "test-model",
    )


def test_case_process_persists_multi_document_json_and_supports_downloads(case_client):
    provider = _fake_provider(_dispatch_ai)
    files = [
        (
            "files",
            (
                "sale_deed.txt",
                (
                    "SALE DEED\nDocument No: DOC-2024-4512\nRegistration Date: 18/06/2024\n"
                    "Seller: Karthik\nBuyer: Meena\nSurvey No: 342/2A\nSale Amount: Rs. 85,00,000\n"
                ).encode("utf-8"),
                "text/plain",
            ),
        ),
        (
            "files",
            (
                "patta.txt",
                "Patta No: P-123\nOwner: Ravi\nVillage: Salem\n".encode("utf-8"),
                "text/plain",
            ),
        ),
    ]
    with patch("app.get_provider", return_value=provider):
        res = case_client.post(
            "/api/cases/process",
            files=files,
            data={"case_name": "Chennai Land Case", "reference": "REF-100"},
        )

    assert res.status_code == 200
    case = res.json()["case"]
    assert case["case_name"] == "Chennai Land Case"
    assert case["reference"] == "REF-100"
    assert case["status"] == "completed"
    assert case["document_count"] == 2
    assert case["completed_count"] == 2
    assert case["failed_count"] == 0
    assert set(case["document_types"]) == {"Sale Deed", "Patta"}

    first, second = case["documents"]
    assert first["filename"] == "sale_deed.txt"
    assert first["document_type"] == "Sale Deed"
    assert first["status"] == "completed"
    assert first["document_json"]["document_number"] == "DOC-2024-4512"
    assert first["document_json"]["summary"] == "Sale of land at Chennai."
    assert first["document_json"]["amounts"] == [
        {"label": "Sale Amount", "value": "₹85,00,000"}
    ]
    assert second["filename"] == "patta.txt"
    assert second["document_type"] == "Patta"
    assert second["document_json"]["property"]["patta_number"] == "P-123"
    assert provider.generate_with_prompt.call_count == 2

    listed = case_client.get("/api/cases").json()
    assert listed["total"] == 1
    assert listed["cases"][0]["id"] == case["id"]
    assert "documents" not in listed["cases"][0]

    searched = case_client.get("/api/cases", params={"search": "patta.txt"}).json()
    assert searched["total"] == 1
    assert case_client.get("/api/cases", params={"search": "no-such-case"}).json()["total"] == 0

    detail = case_client.get(f"/api/cases/{case['id']}")
    assert detail.status_code == 200
    assert len(detail.json()["case"]["documents"]) == 2

    doc_json_res = case_client.get(f"/api/cases/{case['id']}/documents/{first['id']}/json")
    assert doc_json_res.status_code == 200
    assert doc_json_res.headers["content-disposition"].startswith("attachment;")
    assert "sale_deed.json" in doc_json_res.headers["content-disposition"]
    assert doc_json_res.json() == first["document_json"]
    assert "document_json" not in doc_json_res.json()

    bundle_res = case_client.get(f"/api/cases/{case['id']}/json")
    assert bundle_res.status_code == 200
    bundle = bundle_res.json()
    assert bundle["case_id"] == case["id"]
    assert bundle["case_name"] == "Chennai Land Case"
    assert bundle["documents"][0]["document_json"]["document_number"] == "DOC-2024-4512"
    assert bundle["documents"][1]["document_json"]["document_type"] == "Patta"
    assert "backend" not in bundle_res.text.lower()

    deleted = case_client.delete(f"/api/cases/{case['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert case_client.get(f"/api/cases/{case['id']}").status_code == 404
    assert case_client.get("/api/cases").json()["total"] == 0


def test_case_process_validates_uploads(case_client):
    provider = _fake_provider()
    with patch("app.get_provider", return_value=provider):
        no_files = case_client.post("/api/cases/process", data={"case_name": "No files"})
        assert no_files.status_code == 400

        wrong_type = case_client.post(
            "/api/cases/process",
            files=[("files", ("deed.pdf", b"%PDF-1.4", "application/pdf"))],
        )
        assert wrong_type.status_code == 400
        assert wrong_type.json()["error_type"] == "invalid_file_type"

        empty = case_client.post(
            "/api/cases/process",
            files=[("files", ("empty.txt", b"   \n", "text/plain"))],
        )
        assert empty.status_code == 400

        bad_encoding = case_client.post(
            "/api/cases/process",
            files=[("files", ("bad.txt", b"\x80\x81\x82", "text/plain"))],
        )
        assert bad_encoding.status_code == 400
        assert "not readable" in bad_encoding.json()["error"].lower()

    assert provider.generate_with_prompt.call_count == 0
    assert case_client.get("/api/cases").json()["total"] == 0


def test_case_process_reports_analysis_unavailable_without_tech_details(case_client):
    provider = _fake_provider(configured=False)
    with patch("app.get_provider", return_value=provider):
        res = case_client.post(
            "/api/cases/process",
            files=[("files", ("deed.txt", b"SALE DEED\nDocument No: DOC-1\n", "text/plain"))],
        )

    assert res.status_code == 503
    body = res.json()
    assert body["error_type"] == "service_unavailable"
    message = body["error"].lower()
    for tech_term in ("gemini", "api key", "api_key", "env", "backend", "provider"):
        assert tech_term not in message
    assert "required_env" not in body
    assert case_client.get("/api/cases").json()["total"] == 0
    assert provider.generate_with_prompt.call_count == 0


def test_case_process_saves_partial_failure_with_friendly_error(case_client):
    def handler(_system_instruction: str, user_prompt: str):
        if "Source file name: bad.txt" in user_prompt:
            raise AIProviderError(
                "Gemini API returned HTTP 502: invalid api key", status_code=502, provider="gemini"
            )
        return (
            json.dumps({"document_type": "Gift Deed", "owner_name": "Lakshmi", "summary": "Gift of land."}),
            "test-model",
        )

    provider = _fake_provider(handler)
    files = [
        (
            "files",
            (
                "good.txt",
                b"GIFT DEED\nGift Deed registered at Chennai\nOwner: Lakshmi\nSurvey No: 10/2\n",
                "text/plain",
            ),
        ),
        (
            "files",
            (
                "bad.txt",
                b"SALE DEED\nDocument No: DOC-9\nSeller: Arun\nBuyer: Bala\n",
                "text/plain",
            ),
        ),
    ]
    with patch("app.get_provider", return_value=provider):
        res = case_client.post(
            "/api/cases/process", files=files, data={"case_name": "Partial Case"}
        )

    assert res.status_code == 200
    case = res.json()["case"]
    assert case["status"] == "partial"
    assert case["completed_count"] == 1
    assert case["failed_count"] == 1
    good, bad = case["documents"]
    assert good["status"] == "completed"
    assert good["document_json"]["document_type"] == "Gift Deed"
    assert bad["status"] == "failed"
    assert bad["document_json"] is None
    assert "gemini" not in bad["error"].lower()
    assert "api key" not in bad["error"].lower()
    assert case["document_types"] == ["Gift Deed"]

    bad_json = case_client.get(f"/api/cases/{case['id']}/documents/{bad['id']}/json")
    assert bad_json.status_code == 404


def test_case_process_handles_multi_block_document_with_single_ai_call(case_client):
    text = _long_multi_block_document()
    provider = _fake_provider(
        lambda _sys, _prompt: (
            json.dumps(
                {
                    "document_type": "Sale Deed",
                    "document_number": "DOC-2024-4512",
                    "summary": "Multi-page sale deed.",
                }
            ),
            "test-model",
        )
    )
    with patch("app.get_provider", return_value=provider):
        res = case_client.post(
            "/api/cases/process",
            files=[("file", ("multi_page.txt", text.encode("utf-8"), "text/plain"))],
            data={"case_name": "Multi Page Case"},
        )

    assert res.status_code == 200
    case = res.json()["case"]
    assert case["document_count"] == 1
    doc = case["documents"][0]
    assert doc["status"] == "completed"
    assert doc["document_json"]["document_number"] == "DOC-2024-4512"
    assert doc["original_char_count"] == len(text)
    assert 0 < doc["cleaned_char_count"] <= len(text)
    assert 0 < doc["summary_char_count"] < doc["original_char_count"]
    assert doc["reduction_percent"] > 0
    assert provider.generate_with_prompt.call_count == 1
    _system_instruction, user_prompt = provider.generate_with_prompt.call_args.args
    assert "--- Page 1 ---" not in user_prompt
    assert len(user_prompt) < len(text) + 2500


def test_decode_raw_text_bytes_handles_utf16_and_rejects_binary():
    text = "Patta No 123\nOwner: Ravi"
    assert decode_raw_text_bytes(text.encode("utf-16")) == text
    with pytest.raises(CaseInputError):
        decode_raw_text_bytes(b"\x80\x81\x82", filename="bad.txt")
    with pytest.raises(CaseInputError):
        decode_raw_text_bytes(b"", filename="empty.txt")


# ---------------------------------------------------------------------------
# Configurable Gemini endpoint URL and auth header
# ---------------------------------------------------------------------------


def _ok_gemini_response() -> MagicMock:
    response = MagicMock()
    response.ok = True
    response.status_code = 200
    response.headers = {}
    response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]
    }
    return response


def _gemini_cfg(**overrides) -> Config:
    base = dict(
        gemini_api_key="secret-key",
        gemini_model=DEFAULT_GEMINI_MODEL,
        gemini_fallback_models=[],
        gemini_max_retries=0,
        gemini_retry_backoff_seconds=0.0,
    )
    base.update(overrides)
    return Config(**base)


def test_gemini_provider_full_endpoint_url_prefers_embedded_model():
    endpoint = "https://proxy.example/v1beta/models/gemini-2.5-pro:generateContent"
    provider = GeminiProvider(_gemini_cfg(gemini_base_url=endpoint))
    assert provider.model == "gemini-2.5-pro"

    with patch(
        "ai_service.gemini_provider.requests.post", return_value=_ok_gemini_response()
    ) as mock_post:
        text, model_used = provider.generate_with_prompt("sys", "user")

    assert text == '{"ok": true}'
    assert model_used == "gemini-2.5-pro"
    assert mock_post.call_args.args[0] == endpoint


def test_gemini_provider_full_endpoint_replaces_model_for_fallback():
    endpoint = "https://proxy.example/v1beta/models/gemini-2.5-pro:generateContent"
    provider = GeminiProvider(
        _gemini_cfg(
            gemini_base_url=endpoint,
            gemini_fallback_models=["gemini-2.5-flash"],
        )
    )
    assert provider.model == "gemini-2.5-pro"
    assert (
        provider._build_request_url("gemini-2.5-flash")
        == "https://proxy.example/v1beta/models/gemini-2.5-flash:generateContent"
    )


def test_gemini_provider_supports_model_template_and_custom_auth_header():
    provider = GeminiProvider(
        _gemini_cfg(
            gemini_model="custom-model",
            gemini_base_url="https://proxy.example/v1/{model}:generateContent",
            gemini_auth_header="Authorization",
            gemini_auth_prefix="Bearer",
        )
    )
    assert provider.model == "custom-model"

    with patch(
        "ai_service.gemini_provider.requests.post", return_value=_ok_gemini_response()
    ) as mock_post:
        provider.generate_with_prompt("sys", "user")

    assert mock_post.call_args.args[0] == "https://proxy.example/v1/custom-model:generateContent"
    headers = mock_post.call_args.kwargs["headers"]
    assert headers["Authorization"] == "Bearer secret-key"
    assert "x-goog-api-key" not in headers
