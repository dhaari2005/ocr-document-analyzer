"""Case-level pipeline: raw OCR text files -> cleaned -> summarized -> AI JSON.

Each uploaded plain-text document is processed independently:
  1. Decode the raw bytes (UTF-8 / BOM-aware UTF-16/UTF-32 text only).
  2. Remove OCR noise with the deterministic cleaner (no AI call).
  3. Reduce token usage with the block-based extractive summarizer (no AI call).
  4. Detect a document-type hint and run one AI extraction call.
  5. Normalize the result into one JSON object per document (multi-block merged).

Every document is stored in the case repository even when its AI analysis fails,
so a single failing document never discards the other results in the case.
"""

from __future__ import annotations

import codecs
import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from ai_service.base import AIProviderError, AIProviderNotConfiguredError
from services.case_store import SQLiteCaseRepository
from services.document_extractor import (
    detect_document_type_hint,
    extract_document_json,
    normalize_document_type,
)
from services.document_summarizer import summarize_ocr_text
from services.json_validator import InvalidJSONResponseError
from services.text_cleaner import CleaningOptions, clean_ocr_text

logger = logging.getLogger("ocr_pipeline.case_pipeline")

_BOM_ENCODINGS: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)

_UNREADABLE_MESSAGE = "No readable text was found in this file."
_FILENAME_SAFE_RE = re.compile(r"[^\w.\-() ]+", re.UNICODE)


class CaseInputError(ValueError):
    """Raised when uploaded case inputs are empty, unreadable or too large."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class _UnreadableDocumentError(ValueError):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clean_optional(value: Any) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split()).strip()
    return text or None


def sanitize_filename(raw_name: Any, fallback: str = "document.txt") -> str:
    name = Path(str(raw_name or "").strip().replace("\\", "/")).name
    name = _FILENAME_SAFE_RE.sub("_", name).strip(" .")
    if not name:
        return fallback
    return name[:180]


def decode_raw_text_bytes(data: bytes, *, filename: str = "") -> str:
    """Decode raw text file bytes into plain text or raise a friendly input error."""
    label = filename or "The uploaded file"
    if not data:
        raise CaseInputError(f"{label} is empty.", 400)

    encoding = "utf-8"
    for bom, bom_encoding in _BOM_ENCODINGS:
        if data.startswith(bom):
            encoding = bom_encoding
            break

    try:
        text = data.decode(encoding)
    except UnicodeDecodeError as exc:
        raise CaseInputError(
            f"{label} is not readable text. Please upload a UTF-8 text file.",
            400,
        ) from exc

    if text.startswith("\ufeff"):
        text = text[1:]
    if "\x00" in text:
        raise CaseInputError(
            f"{label} is not readable text. Please upload a UTF-8 text file.",
            400,
        )
    if not text.strip():
        raise CaseInputError(f"{label} is empty.", 400)
    return text


def _clean_document_text(raw_text: str, warnings: list[str]) -> str:
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return ""
    try:
        result = clean_ocr_text(normalized, options=CleaningOptions())
        cleaned = (result.get("cleaned_text") or "").strip()
    except Exception:
        logger.exception("Deterministic cleaning failed; keeping original text")
        warnings.append("Some cleanup steps could not be applied; the original text was kept.")
        return normalized

    if not cleaned:
        warnings.append("Automatic cleanup removed all content, so the original text was kept.")
        return normalized
    if len(normalized) >= 80 and len(cleaned) < len(normalized) * 0.2:
        warnings.append("Automatic cleanup removed too much content, so the original text was kept.")
        return normalized
    return cleaned


def _is_readable(text: str) -> bool:
    if not text or not text.strip():
        return False
    alnum_count = sum(1 for ch in text if ch.isalnum())
    return alnum_count >= 2


def _is_provider_configured(provider: Any) -> tuple[bool, str]:
    check = getattr(provider, "is_configured", None)
    if not callable(check):
        return True, ""
    try:
        result = check()
    except Exception:
        logger.exception("Provider configuration check failed")
        return False, "Provider configuration check failed."
    if isinstance(result, tuple) and len(result) == 2:
        return bool(result[0]), str(result[1] or "")
    return True, ""


def _friendly_document_error(exc: Exception) -> str:
    if isinstance(exc, _UnreadableDocumentError):
        return str(exc)
    if isinstance(exc, AIProviderNotConfiguredError):
        return "Document analysis is not available right now. Please try again later."
    if isinstance(exc, InvalidJSONResponseError):
        return "This document could not be analyzed because the analysis result was incomplete."
    if isinstance(exc, AIProviderError):
        return "This document could not be analyzed right now. Please try again later."
    return "This document could not be processed. Please try again."


def _process_document(
    *,
    doc_index: int,
    filename: str,
    raw_text: str,
    provider: Any,
    cfg: Any,
) -> dict[str, Any]:
    started = time.perf_counter()
    warnings: list[str] = []
    original_chars = len(raw_text)
    cleaned_chars = 0
    summary_chars = 0
    reduction_percent = 0.0
    type_hint = "Other"
    document_type = "Other"
    model_used: str | None = None
    document_json: dict[str, Any] | None = None
    status = "completed"
    error: str | None = None

    try:
        cleaned = _clean_document_text(raw_text, warnings)
        cleaned_chars = len(cleaned)
        if not _is_readable(cleaned):
            raise _UnreadableDocumentError(_UNREADABLE_MESSAGE)

        summary_result = summarize_ocr_text(
            cleaned,
            target_ratio=_safe_float(getattr(cfg, "summary_target_ratio", 0.55), 0.55),
            max_chars=_safe_int(getattr(cfg, "summary_max_chars", 18000), 18000),
        )
        summarized = (summary_result.get("summary_text") or "").strip()
        if not summarized:
            summarized = cleaned
        summary_chars = len(summarized)
        reduction_percent = float((summary_result.get("stats") or {}).get("reduction_percent") or 0.0)

        type_hint = detect_document_type_hint(summarized)
        if type_hint == "Other":
            type_hint = detect_document_type_hint(cleaned)

        extracted = extract_document_json(
            summarized,
            provider,
            filename=filename,
            type_hint=type_hint,
        )
        raw_document = extracted.get("document")
        if not isinstance(raw_document, dict):
            raise InvalidJSONResponseError("Extraction returned no document object.")
        document_json = raw_document
        document_type = normalize_document_type(document_json.get("document_type"))
        document_json["document_type"] = document_type
        model_used = extracted.get("model")
    except Exception as exc:
        status = "failed"
        error = _friendly_document_error(exc)
        document_json = None
        document_type = "Other"
        logger.warning("Case document '%s' failed: %s", filename, exc)

    return {
        "id": uuid.uuid4().hex[:16],
        "document_index": doc_index,
        "filename": filename,
        "status": status,
        "error": error,
        "document_type": document_type,
        "document_type_hint": type_hint,
        "model": model_used,
        "document_json": document_json,
        "original_char_count": original_chars,
        "cleaned_char_count": cleaned_chars,
        "summary_char_count": summary_chars,
        "reduction_percent": reduction_percent,
        "processing_ms": round((time.perf_counter() - started) * 1000, 1),
        "warnings": warnings,
    }


def _default_case_name(filenames: list[str]) -> str:
    if not filenames:
        return "Document Case"
    first_stem = Path(filenames[0]).stem or filenames[0]
    if len(filenames) == 1:
        return first_stem[:120]
    return f"{first_stem[:100]} and {len(filenames) - 1} more"


def process_case_documents(
    raw_documents: Sequence[dict[str, Any]],
    *,
    provider: Any,
    repository: SQLiteCaseRepository,
    cfg: Any = None,
    case_name: str | None = None,
    reference: str | None = None,
) -> dict[str, Any]:
    """Process all raw OCR documents in a case and persist the resulting JSON."""
    documents = list(raw_documents or [])
    if not documents:
        raise CaseInputError("Please select at least one text file to process.", 400)

    max_files = max(1, _safe_int(getattr(cfg, "max_case_files", 50), 50))
    if len(documents) > max_files:
        raise CaseInputError(
            f"Too many files were selected. Please upload up to {max_files} files at a time.",
            413,
        )
    max_total_chars = max(1, _safe_int(getattr(cfg, "max_case_total_chars", 5_000_000), 5_000_000))

    decoded: list[tuple[str, str]] = []
    total_chars = 0
    for idx, item in enumerate(documents, start=1):
        filename = sanitize_filename(item.get("filename"), fallback=f"document-{idx}.txt")
        content = item.get("content")
        if isinstance(content, bytes):
            text = decode_raw_text_bytes(content, filename=filename)
        elif isinstance(content, str):
            if not content.strip():
                raise CaseInputError(f"{filename} is empty.", 400)
            text = content
        else:
            raise CaseInputError(f"{filename} is empty.", 400)
        total_chars += len(text)
        if total_chars > max_total_chars:
            raise CaseInputError(
                "The selected files are too large to process together. Please split them into smaller batches.",
                413,
            )
        decoded.append((filename, text))

    configured, _message = _is_provider_configured(provider)
    if not configured:
        raise AIProviderNotConfiguredError(
            "Document analysis is not available right now. Please try again later.",
            provider=getattr(provider, "name", None),
            required_env=list(getattr(provider, "required_env", []) or []),
        )

    created_at = _utc_now()
    tasks = [
        {"doc_index": idx, "filename": filename, "raw_text": text}
        for idx, (filename, text) in enumerate(decoded, start=1)
    ]
    workers = max(1, _safe_int(getattr(cfg, "multi_doc_max_workers", 1), 1))
    workers = min(workers, len(tasks))

    processed: list[dict[str, Any]] = []
    if workers <= 1:
        for task in tasks:
            processed.append(
                _process_document(
                    doc_index=task["doc_index"],
                    filename=task["filename"],
                    raw_text=task["raw_text"],
                    provider=provider,
                    cfg=cfg,
                )
            )
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(
                    _process_document,
                    doc_index=task["doc_index"],
                    filename=task["filename"],
                    raw_text=task["raw_text"],
                    provider=provider,
                    cfg=cfg,
                )
                for task in tasks
            ]
            processed = [future.result() for future in futures]

    for record in processed:
        record["created_at"] = created_at

    completed = [doc for doc in processed if doc["status"] == "completed"]
    failed = [doc for doc in processed if doc["status"] != "completed"]
    document_types: list[str] = []
    for doc in completed:
        doc_type = doc.get("document_type") or "Other"
        if doc_type not in document_types:
            document_types.append(doc_type)

    if not failed:
        overall_status = "completed"
    elif completed:
        overall_status = "partial"
    else:
        overall_status = "failed"

    case_record = {
        "id": uuid.uuid4().hex[:16],
        "case_name": _clean_optional(case_name) or _default_case_name([name for name, _ in decoded]),
        "reference": _clean_optional(reference),
        "status": overall_status,
        "document_count": len(processed),
        "completed_count": len(completed),
        "failed_count": len(failed),
        "document_types": document_types,
        "total_original_chars": sum(doc["original_char_count"] for doc in processed),
        "total_summary_chars": sum(doc["summary_char_count"] for doc in processed),
        "documents": processed,
        "created_at": created_at,
        "updated_at": _utc_now(),
    }
    return repository.save_case(case_record)
