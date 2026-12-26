"""Reusable AI Document Understanding & Supporting Document Recommendation service.

Reuses the existing configured AIProvider (e.g. GeminiProvider) via
`generate_with_prompt(...)` — NO duplicate Gemini integration, NO mocks, and
NO hardcoded analysis or recommendations.

Features:
    - Identifies ANY actual document type (Sale Deed, Gift Deed, Loan Application,
      Rental Agreement, Resume, Medical Report, Employment Agreement, Bank Statement,
      Insurance Document, or any other legal/general document).
    - Processes the COMPLETE extracted text using safe paragraph-aware chunking
      with overlap and multi-chunk synthesis so long documents are never silently
      truncated or ignored.
    - Distinguishes explicitly Required documents (mentioned in the text),
      AI-Recommended documents, and Optional documents — each with a grounded reason.
    - Formats output as clean human-readable plain text (no raw JSON in UI).
"""

from __future__ import annotations

import json
import re
from typing import Any

from services.json_validator import parse_ai_json_response


DEFAULT_MAX_CHUNK_CHARS = 24_000
DEFAULT_CHUNK_OVERLAP_CHARS = 800
_MIN_READABLE_CHARS = 20
_ALNUM_OR_INDIC_RE = re.compile(r"[A-Za-z0-9\u0B80-\u0BFF\u0900-\u097F]")


class UnreadableDocumentError(ValueError):
    """Raised when document text is empty or contains insufficient readable characters."""


SINGLE_PASS_SYSTEM_INSTRUCTION = (
    "You are an intelligent document understanding and supporting document recommendation assistant. "
    "Read the COMPLETE provided document text (English, Tamil, Hindi, or multilingual) — do NOT judge "
    "only by the title or first paragraph. Analyze ALL sections, parties, dates, amounts, clauses, "
    "purpose, requirements, conditions, and supporting references.\n"
    "RULES:\n"
    "  (1) Identify the ACTUAL document type accurately (e.g., Sale Deed, Gift Deed, Loan Application, "
    "Rental Agreement, Resume, Medical Report, Employment Agreement, Bank Statement, Insurance Document, "
    "or any other specific document type). Do NOT force it into Sale Deed or Gift Deed.\n"
    "  (2) Base ALL analysis and recommendations strictly on the actual document content and purpose. "
    "Do NOT invent facts absent from the text.\n"
    "  (3) Clearly distinguish supporting documents into three categories:\n"
    "      - required_supporting_documents: ONLY documents explicitly mentioned as required in the text.\n"
    "      - recommended_supporting_documents: relevant documents AI suggests for verification or completion "
    "based on this specific document's type and content. Do NOT label AI suggestions as legally mandatory "
    "unless supported by the text.\n"
    "      - optional_supporting_documents: conditionally useful or optional documents (if applicable).\n"
    "  (4) Every document recommendation entry must include a concise factual `reason` tied to this document.\n"
    "  (5) Preserve Tamil and English names, dates, amounts, and identifiers accurately.\n"
    "  (6) Use [] when a list has no entries and \"Not mentioned\" when a key info item is absent.\n"
    "  (7) Return ONLY raw valid JSON with no markdown fences and no extra commentary."
)

CHUNK_SYSTEM_INSTRUCTION = (
    "You are analyzing ONE sequential chunk of a longer document. "
    "Extract ALL factual observations present ONLY in this chunk without skipping any details. "
    "Capture candidate document type clues, purpose clues, names/parties, dates, amounts/financial details, "
    "important clauses, requirements/conditions, explicitly mentioned required documents, and relevant notes. "
    "Do NOT invent facts. Return ONLY valid JSON with no markdown fences."
)

SYNTHESIS_SYSTEM_INSTRUCTION = (
    "You are synthesizing structured notes extracted from ALL sequential chunks of a long document "
    "into ONE complete, unified document understanding and supporting document recommendation report. "
    "Consider EVERY chunk equally so later pages are never ignored. "
    "Clearly distinguish required_supporting_documents (ONLY those explicitly mentioned in the text), "
    "recommended_supporting_documents (AI-suggested based on the document type and actual content, "
    "NOT presented as legally mandatory unless supported by the text), and optional_supporting_documents. "
    "Every entry must include a grounded `reason`. Return ONLY valid JSON with no markdown fences."
)

ANALYSIS_SCHEMA: dict[str, Any] = {
    "detected_document_type": "",
    "document_purpose": "",
    "complete_text_analysis": "",
    "key_information": {
        "names_and_parties": [],
        "dates": [],
        "amounts_and_financial_details": [],
        "important_clauses": [],
        "requirements_and_conditions": [],
        "other_supporting_details": [],
    },
    "required_supporting_documents": [{"document": "", "reason": ""}],
    "recommended_supporting_documents": [{"document": "", "reason": ""}],
    "optional_supporting_documents": [{"document": "", "reason": ""}],
}

CHUNK_SCHEMA: dict[str, Any] = {
    "chunk_index": 1,
    "document_type_clues": [],
    "purpose_clues": [],
    "names_and_parties": [],
    "dates": [],
    "amounts_and_financial_details": [],
    "important_clauses": [],
    "requirements_and_conditions": [],
    "explicitly_mentioned_documents": [],
    "other_details": [],
    "chunk_summary_notes": "",
}


def check_document_readability(text: str) -> None:
    """Reject empty or unreadable OCR garbage before invoking AI."""
    if not isinstance(text, str) or not text.strip():
        raise UnreadableDocumentError("Document text is empty. Please provide extracted text first.")

    meaningful_chars = _ALNUM_OR_INDIC_RE.findall(text)
    if len(meaningful_chars) < _MIN_READABLE_CHARS:
        raise UnreadableDocumentError(
            "The document text appears unreadable or too short for reliable analysis "
            f"(only {len(meaningful_chars)} readable characters detected)."
        )


def chunk_document_text(
    text: str,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_CHUNK_OVERLAP_CHARS,
) -> list[str]:
    """Split long document text into overlapping chunks along paragraph/line boundaries."""
    cleaned = text.strip()
    if len(cleaned) <= max_chunk_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total = len(cleaned)

    while start < total:
        end = min(total, start + max_chunk_chars)
        if end < total:
            # Prefer paragraph boundary, then newline, then space near the end of the chunk
            split_at = cleaned.rfind("\n\n", start + max_chunk_chars // 2, end)
            if split_at == -1:
                split_at = cleaned.rfind("\n", start + max_chunk_chars // 2, end)
            if split_at == -1:
                split_at = cleaned.rfind(" ", start + max_chunk_chars // 2, end)
            if split_at != -1 and split_at > start:
                end = split_at

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total:
            break
        start = max(end - overlap_chars, start + 1)

    return chunks


def _build_single_pass_prompt(text: str) -> str:
    schema_str = json.dumps(ANALYSIS_SCHEMA, indent=2)
    return (
        f"{SINGLE_PASS_SYSTEM_INSTRUCTION}\n\n"
        f"Return ONLY valid JSON matching this exact structure:\n"
        f"{schema_str}\n\n"
        f"Complete Extracted Document Text:\n"
        f"\"\"\"\n{text}\n\"\"\""
    )


def _build_chunk_prompt(chunk_text: str, index: int, total: int) -> str:
    schema_str = json.dumps(CHUNK_SCHEMA, indent=2)
    return (
        f"{CHUNK_SYSTEM_INSTRUCTION}\n\n"
        f"This is Chunk {index} of {total}.\n"
        f"Return ONLY valid JSON matching:\n{schema_str}\n\n"
        f"Chunk {index} Text:\n"
        f"\"\"\"\n{chunk_text}\n\"\"\""
    )


def _build_synthesis_prompt(chunk_notes: list[dict[str, Any]], total_chars: int) -> str:
    schema_str = json.dumps(ANALYSIS_SCHEMA, indent=2)
    notes_str = json.dumps(chunk_notes, ensure_ascii=False, indent=2)
    return (
        f"{SYNTHESIS_SYSTEM_INSTRUCTION}\n\n"
        f"Original document total length: {total_chars:,} characters across {len(chunk_notes)} sequential chunks.\n"
        f"Return ONLY valid JSON matching this exact structure:\n{schema_str}\n\n"
        f"Extracted Notes From All Chunks:\n"
        f"{notes_str}"
    )


def _normalize_string(value: Any, fallback: str = "Not mentioned") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return []
    result: list[str] = []
    for item in value:
        if item is None:
            continue
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
    return result


def _normalize_doc_list(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in value:
        if isinstance(entry, dict):
            doc_name = str(entry.get("document") or entry.get("name") or "").strip()
            reason = str(entry.get("reason") or "").strip()
        elif isinstance(entry, str):
            doc_name = entry.strip()
            reason = "Identified from document context."
        else:
            continue
        if not doc_name:
            continue
        dedupe_key = doc_name.lower()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        items.append(
            {
                "document": doc_name,
                "reason": reason or "Relevant for verification or completion based on document content.",
            }
        )
    return items


def normalize_analysis(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize and validate an AI document analysis response cleanly."""
    key_info_raw = raw.get("key_information") if isinstance(raw.get("key_information"), dict) else {}
    return {
        "detected_document_type": _normalize_string(raw.get("detected_document_type"), "Unknown Document"),
        "document_purpose": _normalize_string(raw.get("document_purpose"), "Not clearly stated in the document."),
        "complete_text_analysis": _normalize_string(raw.get("complete_text_analysis"), "No analysis returned."),
        "key_information": {
            "names_and_parties": _normalize_string_list(key_info_raw.get("names_and_parties")),
            "dates": _normalize_string_list(key_info_raw.get("dates")),
            "amounts_and_financial_details": _normalize_string_list(key_info_raw.get("amounts_and_financial_details")),
            "important_clauses": _normalize_string_list(key_info_raw.get("important_clauses")),
            "requirements_and_conditions": _normalize_string_list(key_info_raw.get("requirements_and_conditions")),
            "other_supporting_details": _normalize_string_list(key_info_raw.get("other_supporting_details")),
        },
        "required_supporting_documents": _normalize_doc_list(raw.get("required_supporting_documents")),
        "recommended_supporting_documents": _normalize_doc_list(raw.get("recommended_supporting_documents")),
        "optional_supporting_documents": _normalize_doc_list(raw.get("optional_supporting_documents")),
    }


def format_analysis_to_readable_text(analysis: dict[str, Any]) -> str:
    """Format the validated document analysis into clean, copyable plain text (no JSON)."""
    lines: list[str] = [
        f"Detected Document Type: {analysis['detected_document_type']}",
        f"Document Purpose: {analysis['document_purpose']}",
        "",
        "Complete Text Analysis:",
        analysis["complete_text_analysis"],
        "",
        "Key Information Identified:",
    ]

    key_info = analysis.get("key_information", {})
    key_labels = (
        ("names_and_parties", "Names and Parties"),
        ("dates", "Dates"),
        ("amounts_and_financial_details", "Amounts and Financial Details"),
        ("important_clauses", "Important Clauses"),
        ("requirements_and_conditions", "Requirements and Conditions"),
        ("other_supporting_details", "Other Supporting Details"),
    )
    for key, label in key_labels:
        items = key_info.get(key) or []
        if items:
            lines.append(f"  {label}:")
            for item in items:
                lines.append(f"    - {item}")
        else:
            lines.append(f"  {label}: None identified")

    doc_sections = (
        ("required_supporting_documents", "Required Supporting Documents (Explicitly Mentioned in Document)"),
        ("recommended_supporting_documents", "Recommended Supporting Documents (AI Suggestions)"),
        ("optional_supporting_documents", "Optional Supporting Documents"),
    )
    for key, heading in doc_sections:
        lines.append("")
        lines.append(f"{heading}:")
        entries = analysis.get(key) or []
        if not entries:
            lines.append("  None identified.")
        else:
            for item in entries:
                lines.append(f"  - {item['document']}")
                lines.append(f"    Reason: {item['reason']}")

    return "\n".join(lines)


def analyze_document_and_recommend(
    document_text: str,
    provider: Any,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_CHUNK_OVERLAP_CHARS,
) -> dict[str, Any]:
    """Analyze the complete document text using the existing AIProvider with safe chunking.

    Returns a dictionary containing:
        - analysis: normalized dict for structured plain-text UI rendering
        - readable_text: formatted plain text (copy/download ready)
        - chunks_processed: int
        - model: model identifier used
    """
    check_document_readability(document_text)
    chunks = chunk_document_text(document_text, max_chunk_chars=max_chunk_chars, overlap_chars=overlap_chars)

    if len(chunks) == 1:
        raw_output, model_used = provider.generate_with_prompt(
            SINGLE_PASS_SYSTEM_INSTRUCTION,
            _build_single_pass_prompt(chunks[0]),
        )
        parsed = parse_ai_json_response(raw_output)
        normalized = normalize_analysis(parsed)
    else:
        chunk_notes: list[dict[str, Any]] = []
        model_used = None
        for idx, chunk in enumerate(chunks, start=1):
            raw_chunk, model_used = provider.generate_with_prompt(
                CHUNK_SYSTEM_INSTRUCTION,
                _build_chunk_prompt(chunk, idx, len(chunks)),
            )
            parsed_chunk = parse_ai_json_response(raw_chunk)
            parsed_chunk.setdefault("chunk_index", idx)
            chunk_notes.append(parsed_chunk)

        raw_synthesis, synth_model = provider.generate_with_prompt(
            SYNTHESIS_SYSTEM_INSTRUCTION,
            _build_synthesis_prompt(chunk_notes, len(document_text)),
        )
        model_used = synth_model or model_used
        parsed = parse_ai_json_response(raw_synthesis)
        normalized = normalize_analysis(parsed)

    return {
        "analysis": normalized,
        "readable_text": format_analysis_to_readable_text(normalized),
        "chunks_processed": len(chunks),
        "model": model_used,
    }
