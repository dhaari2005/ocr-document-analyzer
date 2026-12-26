"""API tests verifying strict separation of Stage 1 (noise removal) and Stage 2 (real AI JSON generation)."""

from unittest.mock import MagicMock, patch

import pytest

from app import create_app
from config import Config
from services.json_validator import InvalidJSONResponseError, parse_ai_json_response


@pytest.fixture
def client():
    cfg = Config(
        ai_provider="gemini",
        gemini_api_key="",
        openai_api_key="",
        ai_api_url="",
        flask_debug=False,
    )
    app = create_app(cfg)
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_health_reports_both_stages_and_unconfigured_ai(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.get_json()
    assert body["status"] == "ok"
    assert body["stages"]["noise_removal"] is True
    assert body["stages"]["ai_json_generation"] is True
    assert body["any_ai_configured"] is False


def test_ai_providers_lists_only_real_providers(client):
    res = client.get("/api/ai/providers")
    assert res.status_code == 200
    providers = res.get_json()["providers"]
    ids = [p["id"] for p in providers]
    assert ids == ["gemini", "openai_compatible", "custom_api"]
    assert "local" not in ids
    assert all(p["configured"] is False for p in providers)


def test_stage1_clean_returns_plain_text_not_json_conversion(client):
    raw = "सत्यमेव जयते\nPage 1 of 2\nFor Official Use Only\nSALE DEED\nRegistration No: DOC-12345\n"
    res = client.post("/api/clean?format=text", json={"raw_text": raw})
    assert res.status_code == 200
    assert res.mimetype == "text/plain"
    cleaned = res.get_data(as_text=True)
    assert "SALE DEED" in cleaned
    assert "DOC-12345" in cleaned
    assert "Page 1 of 2" not in cleaned
    assert "For Official Use Only" not in cleaned
    assert "सत्यमेव जयते" not in cleaned


def test_stage1_clean_empty_input_returns_400(client):
    res = client.post("/api/clean", json={"raw_text": "   "})
    assert res.status_code == 400


def test_stage2_missing_credentials_returns_not_configured_never_mock_json(client):
    for provider in ("gemini", "openai_compatible", "custom_api"):
        res = client.post("/api/ai/extract-json", json={"cleaned_text": "SALE DEED text", "provider": provider})
        assert res.status_code == 400
        body = res.get_json()
        assert body["error_type"] == "not_configured"
        assert "data" not in body
        assert len(body["required_env"]) > 0


def test_stage2_empty_input_returns_400(client):
    res = client.post("/api/ai/extract-json", json={"cleaned_text": ""})
    assert res.status_code == 400


def test_stage2_returns_validated_actual_ai_json_response(client):
    fake_ai_output = (
        '{"document_type": "Sale Deed", '
        '"seller_name": "திரு. கார்த்திக்", '
        '"buyer_name": null, '
        '"document_number": "BLR-IND-2024-004512", '
        '"registration_date": "18/06/2024", '
        '"sale_amount": "₹85,00,000.00", '
        '"property_location": "Chennai", '
        '"survey_number": "342/2A", '
        '"property_extent": "2,400 sq.ft.", '
        '"boundaries": {"north": "30 ft Road", "south": "Plot 28"}, '
        '"previous_owner": null, '
        '"current_owner": "திரு. கார்த்திக்", '
        '"possession_details": "Handed over", '
        '"summary": "Should be stripped"}'
    )
    fake_provider = MagicMock()
    fake_provider.name = "gemini"
    fake_provider.display_name = "Google Gemini API"
    fake_provider.generate_json.return_value = (fake_ai_output, "gemini-3.5-flash-lite")

    with patch("app.get_provider", return_value=fake_provider):
        res = client.post(
            "/api/ai/extract-json",
            json={"cleaned_text": "SALE DEED Document Number: BLR-IND-2024-004512", "provider": "gemini"},
        )

    assert res.status_code == 200
    body = res.get_json()
    assert body["provider"] == "gemini"
    assert body["model"] == "gemini-3.5-flash-lite"
    # Raw JSON object MUST stay internal to backend — NOT returned to frontend!
    assert "data" not in body
    text = body["readable_text"]
    assert "Document Type: Sale Deed" in text
    assert "Seller Name: திரு. கார்த்திக்" in text
    assert "Buyer Name: Not Found" in text
    assert "Document Number: BLR-IND-2024-004512" in text
    assert "Previous Owner: Not Found" in text
    assert "Boundaries: North: 30 ft Road; South: Plot 28" in text
    assert "Possession Details: Handed over" in text
    assert "{" not in text and "}" not in text and '"' not in text
    assert "seller_name" not in text
    assert "summary" not in text.lower()
    fake_provider.generate_json.assert_called_once()


def test_stage2_invalid_json_from_ai_returns_422_with_raw_response(client):
    fake_provider = MagicMock()
    fake_provider.name = "gemini"
    fake_provider.display_name = "Google Gemini API"
    fake_provider.generate_json.return_value = ("Sorry, I could not format that: {bad json", "gemini-3.5-flash-lite")

    with patch("app.get_provider", return_value=fake_provider):
        res = client.post("/api/ai/extract-json", json={"cleaned_text": "SALE DEED text"})

    assert res.status_code == 422
    body = res.get_json()
    assert body["error_type"] == "invalid_json"
    assert "{bad json" in body["raw_response"]


def test_json_validator_handles_fences_and_rejects_non_json():
    parsed = parse_ai_json_response('```json\n{"document_type": "Sale Deed", "summary": "drop"}\n```')
    assert parsed == {"document_type": "Sale Deed"}

    with pytest.raises(InvalidJSONResponseError):
        parse_ai_json_response("plain text without json")


def test_stage2_sale_and_gift_deed_schema_validation(client):
    import json
    from ai_service.base import GIFT_DEED_SCHEMA, SALE_DEED_SCHEMA, build_extraction_prompt

    prompt = build_extraction_prompt("Sample cleaned deed text")
    assert '"seller_name"' in prompt
    assert '"possession_details"' in prompt
    assert '"donor_name"' in prompt
    assert '"revocation_clause"' in prompt
    assert "விற்பனைப் பத்திரம்" in prompt
    assert "தானப் பத்திரம்" in prompt

    # Verify Sale Deed AI JSON response passes schema validation untouched
    sale_payload = {**SALE_DEED_SCHEMA, "seller_name": "Mr. Karthik Sundaram", "sale_amount": "₹85,00,000.00"}
    fake_sale_provider = MagicMock()
    fake_sale_provider.name = "gemini"
    fake_sale_provider.display_name = "Google Gemini API"
    fake_sale_provider.generate_json.return_value = (json.dumps(sale_payload), "gemini-3.5-flash-lite")
    with patch("app.get_provider", return_value=fake_sale_provider):
        res_sale = client.post("/api/ai/extract-json", json={"cleaned_text": "SALE DEED test"})
    assert res_sale.status_code == 200
    body_sale = res_sale.get_json()
    assert body_sale["schema_validation"] == {
        "matched_schema": "Sale Deed",
        "expected_key_count": 13,
        "actual_key_count": 13,
        "missing_keys": [],
        "unexpected_keys": [],
        "schema_valid": True,
    }
    assert "data" not in body_sale
    assert "Sale Amount: ₹85,00,000.00" in body_sale["readable_text"]
    assert "Boundaries: Not Found" in body_sale["readable_text"]

    # Verify Gift Deed AI response converts to readable text in exact order
    gift_payload = {**GIFT_DEED_SCHEMA, "donor_name": "Mr. Narayanan Venkat", "revocation_clause": "Irrevocable"}
    fake_gift_provider = MagicMock()
    fake_gift_provider.name = "gemini"
    fake_gift_provider.display_name = "Google Gemini API"
    fake_gift_provider.generate_json.return_value = (json.dumps(gift_payload), "gemini-3.5-flash-lite")
    with patch("app.get_provider", return_value=fake_gift_provider):
        res_gift = client.post("/api/ai/extract-json", json={"cleaned_text": "GIFT DEED test"})
    assert res_gift.status_code == 200
    body_gift = res_gift.get_json()
    assert body_gift["schema_validation"] == {
        "matched_schema": "Gift Deed",
        "expected_key_count": 13,
        "actual_key_count": 13,
        "missing_keys": [],
        "unexpected_keys": [],
        "schema_valid": True,
    }
    assert "data" not in body_gift
    gift_lines = body_gift["readable_text"].splitlines()
    assert gift_lines[0] == "Document Type: Gift Deed"
    assert gift_lines[1] == "Donor Name: Mr. Narayanan Venkat"
    assert gift_lines[2] == "Donee Name: Not Found"
    assert gift_lines[12] == "Revocation Clause: Irrevocable"

    # Verify ?format=text returns raw text/plain
    with patch("app.get_provider", return_value=fake_gift_provider):
        res_txt = client.post("/api/ai/extract-json?format=text", json={"cleaned_text": "GIFT DEED test"})
    assert res_txt.status_code == 200
    assert res_txt.mimetype == "text/plain"
    assert res_txt.get_data(as_text=True).startswith("Document Type: Gift Deed\nDonor Name: Mr. Narayanan Venkat")

    # Verify unexpected/renamed keys are flagged
    bad_schema_payload = {**SALE_DEED_SCHEMA, "renamed_extra_key": "oops"}
    fake_bad_provider = MagicMock()
    fake_bad_provider.name = "gemini"
    fake_bad_provider.display_name = "Google Gemini API"
    fake_bad_provider.generate_json.return_value = (json.dumps(bad_schema_payload), "gemini-3.5-flash-lite")
    with patch("app.get_provider", return_value=fake_bad_provider):
        res_bad = client.post("/api/ai/extract-json", json={"cleaned_text": "SALE DEED test"})
    assert res_bad.status_code == 200
    assert res_bad.get_json()["schema_validation"]["schema_valid"] is False
    assert res_bad.get_json()["schema_validation"]["unexpected_keys"] == ["renamed_extra_key"]


def test_dataset_endpoint_exposes_editable_json_dataset(client):
    res = client.get("/api/dataset")
    assert res.status_code == 200
    body = res.get_json()
    assert "summary" in body
    assert "dataset" in body
    assert "ta" in body["summary"]["languages"]
    assert "en" in body["summary"]["languages"]
    assert body["summary"]["counts"]["protected_keywords"] > 0
    assert body["summary"]["counts"]["transaction_phrases"] > 0


def test_gemini_config_default_and_env_override(monkeypatch):
    from config import DEFAULT_GEMINI_MODEL

    assert DEFAULT_GEMINI_MODEL == "gemini-3.5-flash-lite"

    # When GEMINI_MODEL is unset or blank, fall back to gemini-3.5-flash-lite
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert Config().gemini_model == "gemini-3.5-flash-lite"

    monkeypatch.setenv("GEMINI_MODEL", "   ")
    assert Config().gemini_model == "gemini-3.5-flash-lite"

    # When GEMINI_MODEL is set, Config reads the updated value
    monkeypatch.setenv("GEMINI_MODEL", "gemini-custom-test-model")
    assert Config().gemini_model == "gemini-custom-test-model"


def test_gemini_provider_uses_configured_model_in_request_url():
    from ai_service.gemini_provider import GeminiProvider

    # 1. Custom configured model must appear in actual POST URL
    cfg = Config(gemini_api_key="test-key-only", gemini_model="gemini-custom-test-model")
    provider = GeminiProvider(cfg)
    assert provider.model == "gemini-custom-test-model"

    fake_response = MagicMock()
    fake_response.ok = True
    fake_response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": '{"document_type": "Sale Deed"}'}]}}]
    }

    with patch("ai_service.gemini_provider.requests.post", return_value=fake_response) as mock_post:
        raw_text, model_used = provider.generate_json("SALE DEED sample text")

    assert model_used == "gemini-custom-test-model"
    assert raw_text == '{"document_type": "Sale Deed"}'
    called_url = mock_post.call_args.args[0]
    assert called_url.endswith("/models/gemini-custom-test-model:generateContent")
    assert "gemini-2.5-flash" not in called_url

    # 2. Empty model falls back to gemini-3.5-flash-lite in actual POST URL
    fallback_cfg = Config(gemini_api_key="test-key-only", gemini_model="")
    fallback_provider = GeminiProvider(fallback_cfg)
    assert fallback_provider.model == "gemini-3.5-flash-lite"

    with patch("ai_service.gemini_provider.requests.post", return_value=fake_response) as mock_post_fb:
        _, fb_model_used = fallback_provider.generate_json("SALE DEED sample text")

    assert fb_model_used == "gemini-3.5-flash-lite"
    assert mock_post_fb.call_args.args[0].endswith("/models/gemini-3.5-flash-lite:generateContent")

    # 3. Leading "models/" prefix is normalized cleanly
    prefixed_cfg = Config(gemini_api_key="test-key-only", gemini_model="models/gemini-3.5-flash-lite")
    assert GeminiProvider(prefixed_cfg).model == "gemini-3.5-flash-lite"


def test_readable_formatter_exact_order_and_no_json_syntax():
    from services.readable_formatter import format_deed_json_to_text

    sale_data = {
        "possession_details": "Handed over on 18/06/2024",
        "document_type": "Sale Deed",
        "seller_name": "விற்பனையாளர் கார்த்திக்",
        "buyer_name": "",
        "document_number": "CHN-2024-8742",
        "registration_date": "18/06/2024",
        "sale_amount": "₹85,00,000.00",
        "property_location": None,
        "survey_number": "342/2A",
        "property_extent": "2,400 sq.ft.",
        "boundaries": "North: Road; South: Plot 28",
        "previous_owner": "null",
        "current_owner": "Meenakshi Raman",
    }
    sale_text = format_deed_json_to_text(sale_data)
    sale_lines = sale_text.splitlines()
    assert sale_lines == [
        "Document Type: Sale Deed",
        "Seller Name: விற்பனையாளர் கார்த்திக்",
        "Buyer Name: Not Found",
        "Document Number: CHN-2024-8742",
        "Registration Date: 18/06/2024",
        "Sale Amount: ₹85,00,000.00",
        "Property Location: Not Found",
        "Survey Number: 342/2A",
        "Property Extent: 2,400 sq.ft.",
        "Boundaries: North: Road; South: Plot 28",
        "Previous Owner: Not Found",
        "Current Owner: Meenakshi Raman",
        "Possession Details: Handed over on 18/06/2024",
    ]
    assert "{" not in sale_text and "}" not in sale_text and "_" not in sale_text and '"' not in sale_text
