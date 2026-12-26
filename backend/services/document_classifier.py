"""Reusable AI-based document type detection and recommendation service.

Reuses the existing configured AI provider (e.g. GeminiProvider) without
creating a duplicate AI integration. Evaluates the COMPLETE cleaned document
text (legal clauses, parties, transaction terms, ownership transfer, purpose)
rather than only the title or opening lines.

Supported document types:
    - Sale Deed
    - Gift Deed

Any other document type (e.g., Rental Agreement, Lease Deed, Mortgage Deed,
Power of Attorney, Affidavit, etc.) is explicitly marked as:
    - support_status: "Unsupported Document"
    - recommended_supported_document: "No Suitable Supported Document"
      (unless strong substantive evidence genuinely matches Sale Deed or Gift Deed).
"""

from __future__ import annotations

import json
from typing import Any

from services.json_validator import parse_ai_json_response


SUPPORTED_DOCUMENT_TYPES: tuple[str, ...] = ("Sale Deed", "Gift Deed")
STATUS_SUPPORTED = "Supported Document"
STATUS_UNSUPPORTED = "Unsupported Document"
NO_RECOMMENDATION = "No Suitable Supported Document"

CLASSIFICATION_SYSTEM_INSTRUCTION = (
    "You are a legal document classification and recommendation engine. "
    "Analyze the COMPLETE provided cleaned document text (English, Tamil, or bilingual) — "
    "do NOT rely only on the document title or first few lines. Examine ALL legal clauses, "
    "parties involved, transaction/consideration details, ownership transfer terms, "
    "revocation/acceptance clauses, tenancy/rent/lease obligations, and overall purpose.\n"
    "Supported document types in this application:\n"
    "  1. Sale Deed (விற்பனைப் பத்திரம்)\n"
    "  2. Gift Deed (தானப் பத்திரம்)\n"
    "STRICT RULES:\n"
    "  (1) Identify the ACTUAL document type accurately (e.g., Sale Deed, Gift Deed, "
    "Rental Agreement, Lease Agreement, Mortgage Deed, Power of Attorney, Partition Deed, etc.).\n"
    "  (2) If the complete content truly represents a Sale Deed, set support_status to "
    "\"Supported Document\" and recommended_supported_document to \"Sale Deed\".\n"
    "  (3) If the complete content truly represents a Gift Deed, set support_status to "
    "\"Supported Document\" and recommended_supported_document to \"Gift Deed\".\n"
    "  (4) For ANY other document type, set support_status to \"Unsupported Document\". "
    "NEVER force an unsupported document into Sale Deed or Gift Deed.\n"
    "  (5) When unsupported, set recommended_supported_document to "
    "\"No Suitable Supported Document\" and sufficient_evidence to false, UNLESS the body "
    "clauses contain overwhelming substantive evidence that the document actually functions "
    "as a Sale Deed or Gift Deed despite a misleading title.\n"
    "  (6) Provide a concise, grounded `reason` explaining which parties, clauses, "
    "transaction details, and ownership provisions across the full document support your decision. "
    "Do NOT hallucinate details absent from the text.\n"
    "  (7) Return ONLY raw valid JSON with no markdown fences or surrounding prose."
)

CLASSIFICATION_SCHEMA: dict[str, Any] = {
    "detected_document_type": None,
    "support_status": f"{STATUS_SUPPORTED} | {STATUS_UNSUPPORTED}",
    "recommended_supported_document": f"Sale Deed | Gift Deed | {NO_RECOMMENDATION}",
    "sufficient_evidence": False,
    "reason": None,
}


def build_classification_prompt(cleaned_text: str) -> str:
    schema_str = json.dumps(CLASSIFICATION_SCHEMA, indent=2)
    return (
        f"{CLASSIFICATION_SYSTEM_INSTRUCTION}\n\n"
        f"Return ONLY valid JSON matching this exact structure:\n"
        f"{schema_str}\n\n"
        f"Complete Cleaned Document Text:\n"
        f"\"\"\"\n{cleaned_text}\n\"\"\""
    )


def _match_supported_type(value: str | None) -> str | None:
    if not value or not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if not normalized:
        return None
    # Exact or clear canonical matches only (never match substrings like "not a sale deed")
    if "not a sale" in normalized or "not sale" in normalized:
        return None
    if "not a gift" in normalized or "not gift" in normalized:
        return None
    if normalized in {"sale deed", "absolute sale deed", "deed of sale", "விற்பனைப் பத்திரம்", "விற்பனை பத்திரம்"}:
        return "Sale Deed"
    if normalized in {"gift deed", "settlement gift deed", "deed of gift", "தானப் பத்திரம்", "தான பத்திரம்"}:
        return "Gift Deed"
    return None


def normalize_classification(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize and guard an AI classification object against forced/invalid recommendations."""
    detected_raw = raw.get("detected_document_type")
    detected = str(detected_raw).strip() if isinstance(detected_raw, str) and detected_raw.strip() else "Unknown Document"

    reason_raw = raw.get("reason")
    reason = str(reason_raw).strip() if isinstance(reason_raw, str) and reason_raw.strip() else ""

    sufficient_evidence = bool(raw.get("sufficient_evidence", False))
    canonical_detected = _match_supported_type(detected)
    canonical_recommended = _match_supported_type(raw.get("recommended_supported_document"))

    if canonical_detected in SUPPORTED_DOCUMENT_TYPES:
        return {
            "detected_document_type": canonical_detected,
            "support_status": STATUS_SUPPORTED,
            "recommended_supported_document": canonical_detected,
            "reason": reason or f"Full-document analysis confirms this is a {canonical_detected}.",
        }

    # Unsupported document: NEVER force into Sale Deed or Gift Deed unless explicit sufficient evidence exists
    if canonical_recommended in SUPPORTED_DOCUMENT_TYPES and sufficient_evidence and reason:
        recommended = canonical_recommended
    else:
        recommended = NO_RECOMMENDATION

    return {
        "detected_document_type": detected,
        "support_status": STATUS_UNSUPPORTED,
        "recommended_supported_document": recommended,
        "reason": reason
        or f"Full-document analysis identified this as '{detected}', which is not among the supported types (Sale Deed, Gift Deed).",
    }


def split_combined_ai_response(parsed_json: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Split a combined AI response into (extracted_data, document_recommendation).

    Backward compatible:
      - Combined format: `{"document_classification": {...}, "extracted_data": {... | null}}`
        -> returns `(extracted_data, normalized_recommendation)`
      - Legacy flat format: `{"document_type": "Sale Deed", ...}`
        -> returns `(parsed_json, None)`
    """
    if "document_classification" in parsed_json and isinstance(parsed_json["document_classification"], dict):
        recommendation = normalize_classification(parsed_json["document_classification"])
        extracted = parsed_json.get("extracted_data")
        if isinstance(extracted, dict):
            return extracted, recommendation
        return None, recommendation

    return parsed_json, None


def classify_and_recommend_document(cleaned_text: str, provider: Any) -> tuple[dict[str, Any], str | None]:
    """Standalone reusable classifier reusing an existing AIProvider instance."""
    raw_output, model_used = provider.generate_with_prompt(
        CLASSIFICATION_SYSTEM_INSTRUCTION,
        build_classification_prompt(cleaned_text),
    )
    parsed = parse_ai_json_response(raw_output)
    return normalize_classification(parsed), model_used
