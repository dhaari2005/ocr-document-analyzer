"""Tests for AI-Based Document Type Detection and Recommendation."""

import json
from unittest.mock import MagicMock, patch

import pytest

from ai_service.base import GIFT_DEED_SCHEMA, SALE_DEED_SCHEMA, build_extraction_with_classification_prompt
from app import create_app
from config import Config
from services.document_classifier import (
    NO_RECOMMENDATION,
    STATUS_SUPPORTED,
    STATUS_UNSUPPORTED,
    normalize_classification,
    split_combined_ai_response,
)


@pytest.fixture
def client():
    app = create_app(Config(ai_provider="gemini", gemini_api_key="test-key", flask_debug=False))
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_sale_deed_detection_recommendation_and_unchanged_readable_text(client):
    combined_response = {
        "document_classification": {
            "detected_document_type": "Sale Deed",
            "support_status": STATUS_SUPPORTED,
            "recommended_supported_document": "Sale Deed",
            "sufficient_evidence": True,
            "reason": "Full document transfers absolute ownership from Seller Mr. Karthik to Buyer Mrs. Meenakshi for sale consideration ₹85,00,000.00 with possession handed over.",
        },
        "extracted_data": {
            **SALE_DEED_SCHEMA,
            "seller_name": "Mr. Karthik Sundaram",
            "buyer_name": "Mrs. Meenakshi Raman",
            "sale_amount": "₹85,00,000.00",
        },
    }
    fake_provider = MagicMock()
    fake_provider.name = "gemini"
    fake_provider.display_name = "Google Gemini API"
    fake_provider.generate_json.return_value = (json.dumps(combined_response), "gemini-3.5-flash-lite")

    with patch("app.get_provider", return_value=fake_provider):
        res = client.post("/api/ai/extract-json", json={"cleaned_text": "SALE DEED full text..."})

    assert res.status_code == 200
    body = res.get_json()
    rec = body["document_recommendation"]
    assert rec["detected_document_type"] == "Sale Deed"
    assert rec["support_status"] == STATUS_SUPPORTED
    assert rec["recommended_supported_document"] == "Sale Deed"
    assert "₹85,00,000.00" in rec["reason"]
    # Existing readable plain-text output remains intact & raw JSON is not returned
    assert "data" not in body
    assert "Document Type: Sale Deed" in body["readable_text"]
    assert "Seller Name: Mr. Karthik Sundaram" in body["readable_text"]
    assert "Buyer Name: Mrs. Meenakshi Raman" in body["readable_text"]
    assert "Sale Amount: ₹85,00,000.00" in body["readable_text"]
    # Single API call only
    assert fake_provider.generate_json.call_count == 1


def test_gift_deed_detection_recommendation_and_unchanged_readable_text(client):
    combined_response = {
        "document_classification": {
            "detected_document_type": "Gift Deed",
            "support_status": STATUS_SUPPORTED,
            "recommended_supported_document": "Gift Deed",
            "sufficient_evidence": True,
            "reason": "Full document records voluntary transfer out of natural love and affection from Donor father to Donee daughter with acceptance and an irrevocable clause and no sale consideration.",
        },
        "extracted_data": {
            **GIFT_DEED_SCHEMA,
            "donor_name": "Mr. Narayanan Venkat",
            "donee_name": "Ms. Lakshmi Narayanan",
            "relationship": "Father and Daughter",
            "revocation_clause": "Irrevocable",
        },
    }
    fake_provider = MagicMock()
    fake_provider.name = "gemini"
    fake_provider.display_name = "Google Gemini API"
    fake_provider.generate_json.return_value = (json.dumps(combined_response), "gemini-3.5-flash-lite")

    with patch("app.get_provider", return_value=fake_provider):
        res = client.post("/api/ai/extract-json", json={"cleaned_text": "GIFT DEED full text..."})

    assert res.status_code == 200
    body = res.get_json()
    rec = body["document_recommendation"]
    assert rec["detected_document_type"] == "Gift Deed"
    assert rec["support_status"] == STATUS_SUPPORTED
    assert rec["recommended_supported_document"] == "Gift Deed"
    assert "natural love and affection" in rec["reason"]
    assert "Document Type: Gift Deed" in body["readable_text"]
    assert "Donor Name: Mr. Narayanan Venkat" in body["readable_text"]
    assert "Revocation Clause: Irrevocable" in body["readable_text"]
    assert fake_provider.generate_json.call_count == 1


def test_rental_agreement_marked_unsupported_with_no_forced_recommendation(client):
    rental_text = (
        "RENTAL AGREEMENT\n"
        "Landlord: Mr. Ramesh Babu\n"
        "Tenant: Mr. Vijay Kumar\n"
        "Monthly Rent: ₹18,000 per month\n"
        "Security Deposit: ₹1,00,000 (refundable upon vacating)\n"
        "Lease Period: 11 months from 01/08/2024\n"
        "The Tenant shall not sublet the premises and ownership remains solely with the Landlord."
    )
    combined_response = {
        "document_classification": {
            "detected_document_type": "Rental Agreement",
            "support_status": STATUS_UNSUPPORTED,
            "recommended_supported_document": NO_RECOMMENDATION,
            "sufficient_evidence": False,
            "reason": "The document involves a Landlord and Tenant with monthly rent of ₹18,000, a refundable security deposit, and an 11-month tenancy; ownership remains with the Landlord.",
        },
        "extracted_data": None,
    }
    fake_provider = MagicMock()
    fake_provider.name = "gemini"
    fake_provider.display_name = "Google Gemini API"
    fake_provider.generate_json.return_value = (json.dumps(combined_response), "gemini-3.5-flash-lite")

    with patch("app.get_provider", return_value=fake_provider):
        res = client.post("/api/ai/extract-json", json={"cleaned_text": rental_text})

    assert res.status_code == 200
    body = res.get_json()
    rec = body["document_recommendation"]
    assert rec["detected_document_type"] == "Rental Agreement"
    assert rec["support_status"] == STATUS_UNSUPPORTED
    assert rec["recommended_supported_document"] == NO_RECOMMENDATION
    assert "Landlord" in rec["reason"]
    # Never forced into Sale Deed or Gift Deed extraction
    assert body["readable_text"] == ""
    assert body["schema_validation"] is None


def test_standalone_classify_endpoint_reuses_existing_provider(client):
    classification_json = {
        "detected_document_type": "Rental Agreement",
        "support_status": STATUS_UNSUPPORTED,
        "recommended_supported_document": NO_RECOMMENDATION,
        "sufficient_evidence": False,
        "reason": "Monthly tenancy agreement without transfer of ownership.",
    }
    fake_provider = MagicMock()
    fake_provider.name = "gemini"
    fake_provider.display_name = "Google Gemini API"
    fake_provider.generate_with_prompt.return_value = (json.dumps(classification_json), "gemini-3.5-flash-lite")

    with patch("app.get_provider", return_value=fake_provider):
        res = client.post("/api/ai/classify", json={"cleaned_text": "RENTAL AGREEMENT full text..."})

    assert res.status_code == 200
    body = res.get_json()
    assert body["document_recommendation"]["detected_document_type"] == "Rental Agreement"
    assert body["document_recommendation"]["support_status"] == STATUS_UNSUPPORTED
    assert body["document_recommendation"]["recommended_supported_document"] == NO_RECOMMENDATION
    assert body["model"] == "gemini-3.5-flash-lite"


def test_classifier_guard_prevents_forced_recommendation_without_evidence():
    # Even if an LLM erroneously suggests Sale Deed with sufficient_evidence=False, guard blocks it!
    normalized = normalize_classification(
        {
            "detected_document_type": "Rental Agreement",
            "support_status": "Supported Document",
            "recommended_supported_document": "Sale Deed",
            "sufficient_evidence": False,
            "reason": "It is a rental agreement with monthly rent.",
        }
    )
    assert normalized["support_status"] == STATUS_UNSUPPORTED
    assert normalized["recommended_supported_document"] == NO_RECOMMENDATION


def test_combined_prompt_includes_full_document_and_both_schemas():
    body = "FULL DEED BODY WITH ALL CLAUSES AND OWNERSHIP TERMS"
    prompt = build_extraction_with_classification_prompt(body)
    assert body in prompt
    assert "COMPLETE cleaned document text" in prompt
    assert "do NOT judge only by the title" in prompt
    assert "No Suitable Supported Document" in prompt
    assert '"seller_name"' in prompt
    assert '"donor_name"' in prompt


def test_split_combined_backward_compatible_with_flat_json():
    flat = {"document_type": "Sale Deed", "seller_name": "A"}
    extracted, rec = split_combined_ai_response(flat)
    assert extracted == flat
    assert rec is None
