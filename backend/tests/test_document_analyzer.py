"""Tests for AI Document Understanding & Supporting Document Recommendation."""

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app import create_app
from config import Config
from services.document_analyzer import (
    UnreadableDocumentError,
    analyze_document_and_recommend,
    check_document_readability,
    chunk_document_text,
)


@pytest.fixture
def client():
    app = create_app(Config(ai_provider="gemini", gemini_api_key="test-key", api_reload=False))
    with TestClient(app) as c:
        yield c


DOC_CASES = [
    (
        "Sale Deed",
        "SALE DEED transferring Plot 27 from Karthik to Meenakshi for ₹85,00,000. Encumbrance Certificate required.",
        [{"document": "Encumbrance Certificate", "reason": "Explicitly referenced in deed text."}],
        [{"document": "Previous Sale Deed", "reason": "Helps verify seller's chain of title."}],
        [{"document": "Tax Receipt", "reason": "Useful optional confirmation of cleared dues."}],
    ),
    (
        "Gift Deed",
        "GIFT DEED executed by father Narayanan in favor of daughter Lakshmi out of natural love and affection.",
        [],
        [{"document": "Parent Title Deed", "reason": "Verifies donor ownership before transfer."}],
        [{"document": "Relationship Proof", "reason": "Helpful optional verification of donor-donee relationship."}],
    ),
    (
        "Loan Application",
        "HOME LOAN APPLICATION requesting ₹45,00,000 for 20 years. Applicant must attach PAN Card and last 3 salary slips.",
        [
            {"document": "PAN Card", "reason": "Explicitly requested in the loan application."},
            {"document": "Salary Slips (3 months)", "reason": "Explicitly requested for income proof."},
        ],
        [
            {"document": "Aadhaar Card", "reason": "Commonly suggested for applicant KYC verification."},
            {"document": "Bank Statements", "reason": "Supports income and repayment capacity review."},
        ],
        [{"document": "Income Tax Returns", "reason": "Optional or applicable if self-employed or requested."}],
    ),
    (
        "Rental Agreement",
        "RENTAL AGREEMENT between landlord Ramesh and tenant Vijay for ₹18,000 monthly rent and ₹1,00,000 deposit.",
        [],
        [
            {"document": "Tenant Identity Proof", "reason": "Verifies tenant identity."},
            {"document": "Property Ownership Proof", "reason": "Confirms landlord authority to lease."},
            {"document": "Owner's EB Bill or Property Tax Receipt", "reason": "Supports premises ownership/address."},
        ],
        [{"document": "Tenant Address Proof", "reason": "Useful additional verification record."}],
    ),
    (
        "Resume",
        "RESUME of Priya Nair, Senior Software Engineer, B.E. Computer Science, 6 years experience in Python and React.",
        [],
        [
            {"document": "Educational Certificates", "reason": "Verifies B.E. Computer Science degree."},
            {"document": "Experience Certificates", "reason": "Confirms 6 years of prior employment."},
        ],
        [{"document": "Relevant Skill Certificates", "reason": "Optional confirmation of Python/React credentials."}],
    ),
    (
        "Medical Report",
        "MEDICAL REPORT for patient Arun, HbA1c 7.4%, fasting glucose 142 mg/dL, follow-up advised with physician.",
        [],
        [
            {"document": "Prescription", "reason": "Provides current medication context for follow-up."},
            {"document": "Relevant Test Reports", "reason": "Supports clinical comparison of glucose trends."},
        ],
        [{"document": "Previous Medical Reports", "reason": "Optional baseline if prior records exist."}],
    ),
]


@pytest.mark.parametrize("doc_type,sample_text,required_docs,recommended_docs,optional_docs", DOC_CASES)
def test_analyze_endpoint_all_six_document_types(
    client, doc_type, sample_text, required_docs, recommended_docs, optional_docs
):
    ai_payload = {
        "detected_document_type": doc_type,
        "document_purpose": f"Purpose derived from {doc_type} content.",
        "complete_text_analysis": f"Full analysis covering all details inside {doc_type}.",
        "key_information": {
            "names_and_parties": ["Party A"],
            "dates": ["01/08/2024"],
            "amounts_and_financial_details": [],
            "important_clauses": [],
            "requirements_and_conditions": [],
            "other_supporting_details": [],
        },
        "required_supporting_documents": required_docs,
        "recommended_supporting_documents": recommended_docs,
        "optional_supporting_documents": optional_docs,
    }
    fake_provider = MagicMock()
    fake_provider.name = "gemini"
    fake_provider.display_name = "Google Gemini API"
    fake_provider.generate_with_prompt.return_value = (json.dumps(ai_payload), "gemini-3.5-flash-lite")

    with patch("app.get_provider", return_value=fake_provider):
        res = client.post("/api/ai/analyze", json={"text": sample_text})

    assert res.status_code == 200
    body = res.json()
    assert body["analysis"]["detected_document_type"] == doc_type
    assert body["chunks_processed"] == 1
    assert len(body["analysis"]["required_supporting_documents"]) == len(required_docs)
    assert len(body["analysis"]["recommended_supporting_documents"]) == len(recommended_docs)
    assert len(body["analysis"]["optional_supporting_documents"]) == len(optional_docs)
    assert f"Detected Document Type: {doc_type}" in body["readable_text"]
    assert "{" not in body["readable_text"] and "}" not in body["readable_text"]


def test_long_document_uses_safe_chunking_and_synthesis():
    para_a = "SECTION 1 LOAN DETAILS: Applicant requests home loan of ₹50,00,000. " * 12
    para_b = "SECTION 2 PROPERTY DETAILS: Survey No 112/4 located in Chennai. " * 12
    para_c = "SECTION 3 REQUIRED DOCUMENTS: Submit PAN Card and Bank Statements on final page. " * 12
    long_text = f"{para_a}\n\n{para_b}\n\n{para_c}"

    chunks = chunk_document_text(long_text, max_chunk_chars=900, overlap_chars=120)
    assert len(chunks) >= 3
    assert "SECTION 1" in chunks[0]
    assert "final page" in chunks[-1]

    fake_provider = MagicMock()
    chunk_reply = json.dumps(
        {
            "chunk_index": 1,
            "document_type_clues": ["Loan Application"],
            "purpose_clues": ["Home loan"],
            "names_and_parties": ["Applicant"],
            "dates": [],
            "amounts_and_financial_details": ["₹50,00,000"],
            "important_clauses": [],
            "requirements_and_conditions": [],
            "explicitly_mentioned_documents": ["PAN Card", "Bank Statements"],
            "other_details": [],
            "chunk_summary_notes": "Chunk analyzed.",
        }
    )
    synthesis_reply = json.dumps(
        {
            "detected_document_type": "Loan Application",
            "document_purpose": "Apply for a home loan of ₹50,00,000.",
            "complete_text_analysis": "Synthesized across all chunks including final page requirements.",
            "key_information": {
                "names_and_parties": ["Applicant"],
                "dates": [],
                "amounts_and_financial_details": ["₹50,00,000"],
                "important_clauses": [],
                "requirements_and_conditions": ["Submit PAN Card and Bank Statements"],
                "other_supporting_details": ["Survey No 112/4"],
            },
            "required_supporting_documents": [
                {"document": "PAN Card", "reason": "Explicitly required on the final page."},
                {"document": "Bank Statements", "reason": "Explicitly required on the final page."},
            ],
            "recommended_supporting_documents": [],
            "optional_supporting_documents": [],
        }
    )
    fake_provider.generate_with_prompt.side_effect = [
        (chunk_reply, "gemini-3.5-flash-lite") for _ in chunks
    ] + [(synthesis_reply, "gemini-3.5-flash-lite")]

    result = analyze_document_and_recommend(long_text, fake_provider, max_chunk_chars=900, overlap_chars=120)
    assert result["chunks_processed"] == len(chunks)
    assert fake_provider.generate_with_prompt.call_count == len(chunks) + 1
    assert "final page" in result["analysis"]["complete_text_analysis"]


def test_unreadable_and_empty_documents_return_400(client):
    with pytest.raises(UnreadableDocumentError):
        check_document_readability("@@@ ### ~~~ ||| ...")

    res_empty = client.post("/api/ai/analyze", json={"text": "   "})
    assert res_empty.status_code == 400

    res_garbage = client.post("/api/ai/analyze", json={"text": "=== ||| *** ~~~ ###"})
    assert res_garbage.status_code == 400
    assert res_garbage.json()["error_type"] == "unreadable_document"


def test_analyze_plain_text_format_response(client):
    ai_payload = {
        "detected_document_type": "Resume",
        "document_purpose": "Job application for software engineering role.",
        "complete_text_analysis": "Candidate lists 6 years of Python and React experience.",
        "key_information": {
            "names_and_parties": ["Priya Nair"],
            "dates": [],
            "amounts_and_financial_details": [],
            "important_clauses": [],
            "requirements_and_conditions": [],
            "other_supporting_details": [],
        },
        "required_supporting_documents": [],
        "recommended_supporting_documents": [
            {"document": "Educational Certificates", "reason": "Verifies stated academic degree."}
        ],
        "optional_supporting_documents": [],
    }
    fake_provider = MagicMock()
    fake_provider.name = "gemini"
    fake_provider.display_name = "Google Gemini API"
    fake_provider.generate_with_prompt.return_value = (json.dumps(ai_payload), "gemini-3.5-flash-lite")

    with patch("app.get_provider", return_value=fake_provider):
        res = client.post("/api/ai/analyze?format=text", json={"text": "RESUME of Priya Nair with 6 years Python."})

    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/plain")
    text = res.text
    assert "Detected Document Type: Resume" in text
    assert "Educational Certificates" in text
