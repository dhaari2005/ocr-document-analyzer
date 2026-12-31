"""Real AI model service for Stage 2 (cleaned plain text -> strict Sale Deed / Gift Deed JSON).

Contains NO mock responses, NO hardcoded extraction results, and NO local fallback.
If credentials for the selected AI provider are missing, callers receive a clear
`AIProviderNotConfiguredError` explaining which variables must be set in backend/.env.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any


class AIProviderError(RuntimeError):
    """Raised when calling a configured AI model fails."""

    def __init__(self, message: str, status_code: int = 502, provider: str | None = None, error_type: str = "provider_error"):
        super().__init__(message)
        self.status_code = status_code
        self.provider = provider
        self.error_type = error_type


class AIProviderNotConfiguredError(AIProviderError):
    """Raised when required credentials / endpoint URL for the AI provider are missing."""

    def __init__(self, message: str, provider: str | None = None, required_env: list[str] | None = None):
        super().__init__(message, status_code=400, provider=provider, error_type="not_configured")
        self.required_env = required_env or []


# Exact Sale Deed schema: document_type + 12 required fields (13 keys total)
SALE_DEED_SCHEMA: dict[str, Any] = {
    "document_type": "Sale Deed",
    "seller_name": None,
    "buyer_name": None,
    "document_number": None,
    "registration_date": None,
    "sale_amount": None,
    "property_location": None,
    "survey_number": None,
    "property_extent": None,
    "boundaries": None,
    "previous_owner": None,
    "current_owner": None,
    "possession_details": None,
}

# Exact Gift Deed schema: document_type + 12 required fields (13 keys total)
GIFT_DEED_SCHEMA: dict[str, Any] = {
    "document_type": "Gift Deed",
    "donor_name": None,
    "donee_name": None,
    "relationship": None,
    "gift_details": None,
    "document_number": None,
    "registration_date": None,
    "survey_number": None,
    "property_extent": None,
    "boundaries": None,
    "acceptance": None,
    "ownership_transfer": None,
    "revocation_clause": None,
}

EXPECTED_SCHEMAS: dict[str, dict[str, Any]] = {
    "sale_deed": SALE_DEED_SCHEMA,
    "gift_deed": GIFT_DEED_SCHEMA,
}

DEED_JSON_SCHEMA = EXPECTED_SCHEMAS

SYSTEM_INSTRUCTION = (
    "You are a strict legal deed JSON extraction model. "
    "Analyze the provided cleaned plain-text deed document (English, Tamil, or bilingual). "
    "Step 1: Determine whether the document is a Sale Deed (விற்பனைப் பத்திரம்) or a Gift Deed (தானப் பத்திரம்). "
    "Step 2: Output ONLY the matching exact JSON structure with ALL required keys and NO extra or renamed keys. "
    "STRICT RULES: "
    "(1) Do NOT use a generic schema. Do NOT omit any key. Do NOT rename any key. Do NOT add extra keys. "
    "(2) Do NOT summarize, rewrite, shorten, or invent any information. Copy source values accurately. "
    "(3) For Sale Deed, extract the actual property sale amount into `sale_amount` (never unrelated fees/charges). "
    "(4) Return null (JSON null, not the string 'null' and not guessed values) ONLY when a field is genuinely unavailable. "
    "(5) Do NOT wrap output in markdown code fences or add commentary."
)


def build_extraction_prompt(cleaned_text: str) -> str:
    sale_schema = json.dumps(SALE_DEED_SCHEMA, indent=2)
    gift_schema = json.dumps(GIFT_DEED_SCHEMA, indent=2)
    return (
        f"{SYSTEM_INSTRUCTION}\n\n"
        f"If the document is a Sale Deed (விற்பனைப் பத்திரம்), output EXACTLY these 13 keys (document_type + 12 fields):\n"
        f"{sale_schema}\n\n"
        f"If the document is a Gift Deed (தானப் பத்திரம்), output EXACTLY these 13 keys (document_type + 12 fields):\n"
        f"{gift_schema}\n\n"
        f"Cleaned Deed Plain Text:\n"
        f"\"\"\"\n{cleaned_text}\n\"\"\""
    )


COMBINED_SYSTEM_INSTRUCTION = (
    "You are a legal deed analysis, classification, and strict JSON extraction model. "
    "You must perform TWO tasks in ONE response after reading the COMPLETE cleaned document text "
    "(do NOT judge only by the title or first few lines — examine ALL clauses, parties, transaction "
    "details, ownership terms, tenancy/rent/lease clauses, acceptance/revocation clauses, and overall purpose).\n\n"
    "Supported document types:\n"
    "  1. Sale Deed (விற்பனைப் பத்திரம்)\n"
    "  2. Gift Deed (தானப் பத்திரம்)\n\n"
    "TASK A — document_classification:\n"
    "  - detected_document_type: actual document type (e.g., \"Sale Deed\", \"Gift Deed\", \"Rental Agreement\", \"Mortgage Deed\", etc.).\n"
    "  - support_status: \"Supported Document\" ONLY if the complete content is genuinely a Sale Deed or Gift Deed; otherwise \"Unsupported Document\".\n"
    "  - recommended_supported_document: \"Sale Deed\" or \"Gift Deed\" when supported; for unsupported documents use \"No Suitable Supported Document\" unless overwhelming substantive body evidence matches a supported type.\n"
    "  - sufficient_evidence: true only when the full text contains strong evidence matching a supported type; otherwise false.\n"
    "  - reason: concise factual explanation grounded in the document's clauses, parties, transaction terms, ownership transfer, and purpose. Never hallucinate.\n\n"
    "TASK B — extracted_data:\n"
    "  - If supported (Sale Deed or Gift Deed), output the EXACT matching 13-key schema with NO extra or renamed keys. Use null ONLY when genuinely unavailable. Never summarize, rewrite, or invent values. For Sale Deed, extract the actual property sale amount into `sale_amount` (never unrelated fees).\n"
    "  - If unsupported, set extracted_data to null. NEVER force an unsupported document into Sale Deed or Gift Deed.\n\n"
    "Return ONLY raw valid JSON with no markdown code fences and no surrounding prose."
)


def build_extraction_with_classification_prompt(cleaned_text: str) -> str:
    sale_schema = json.dumps(SALE_DEED_SCHEMA, indent=2)
    gift_schema = json.dumps(GIFT_DEED_SCHEMA, indent=2)
    return (
        f"{COMBINED_SYSTEM_INSTRUCTION}\n\n"
        f"Return ONLY valid JSON with this top-level structure:\n"
        f"{{\n"
        f'  "document_classification": {{\n'
        f'    "detected_document_type": "<actual document type>",\n'
        f'    "support_status": "Supported Document | Unsupported Document",\n'
        f'    "recommended_supported_document": "Sale Deed | Gift Deed | No Suitable Supported Document",\n'
        f'    "sufficient_evidence": false,\n'
        f'    "reason": "<factual reason based on complete document analysis>"\n'
        f"  }},\n"
        f'  "extracted_data": <matching exact 13-key object below, OR null if Unsupported Document>\n'
        f"}}\n\n"
        f"If Sale Deed (விற்பனைப் பத்திரம்), `extracted_data` MUST have EXACTLY these 13 keys:\n"
        f"{sale_schema}\n\n"
        f"If Gift Deed (தானப் பத்திரம்), `extracted_data` MUST have EXACTLY these 13 keys:\n"
        f"{gift_schema}\n\n"
        f"Complete Cleaned Document Text:\n"
        f"\"\"\"\n{cleaned_text}\n\"\"\""
    )


class AIProvider(ABC):
    """Contract for real AI providers that convert cleaned plain text into JSON."""

    name: str = "base"
    display_name: str = "Base AI Provider"
    required_env: list[str] = []

    @abstractmethod
    def is_configured(self) -> tuple[bool, str]:
        """Return (configured, detail_message)."""

    @abstractmethod
    def generate_with_prompt(self, system_instruction: str, user_prompt: str) -> tuple[Any, str | None]:
        """Execute a JSON-mode request against the provider using the supplied prompts."""

    def generate_json(self, cleaned_text: str) -> tuple[Any, str | None]:
        """Single-call full-document classification + exact deed JSON extraction."""
        return self.generate_with_prompt(
            COMBINED_SYSTEM_INSTRUCTION,
            build_extraction_with_classification_prompt(cleaned_text),
        )

    def extract_text_from_image(
        self,
        image_bytes: bytes,
        mime_type: str = "image/png",
        page_label: str = "",
    ) -> tuple[str, str | None]:
        """Optional vision OCR capability for scanned PDF pages and uploaded images."""
        raise AIProviderError(
            f"{self.display_name} does not support direct image OCR.",
            status_code=400,
            provider=self.name,
            error_type="ocr_not_supported",
        )

    def metadata(self) -> dict[str, Any]:
        configured, status = self.is_configured()
        return {
            "id": self.name,
            "name": self.display_name,
            "configured": configured,
            "status": status,
            "required_env": self.required_env,
        }
