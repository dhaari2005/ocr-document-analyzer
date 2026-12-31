"""Independent Multi-Document PDF & Single-Image Analysis Pipeline.

Reuses all existing services WITHOUT replacing or duplicating them:
  - `services.text_cleaner.clean_ocr_text`
  - `services.document_analyzer.analyze_document_and_recommend`
  - `services.document_classifier.split_combined_ai_response`
  - `services.json_validator.parse_ai_json_response` / `inspect_deed_schema`
  - `services.readable_formatter.format_deed_json_to_text`
  - Existing configured `AIProvider` (Gemini / OpenAI-compatible Qwen / Custom HTTP)

Strict isolation guarantee:
  Each detected document in a multi-document PDF is processed independently.
  One document's content or extracted fields are NEVER passed into another
  document's AI prompt.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from ai_service.base import AIProviderError, AIProviderNotConfiguredError
from services.doc_library import generate_and_save_individual_pdfs
from services.document_analyzer import (
    UnreadableDocumentError,
    analyze_document_and_recommend,
)
from services.document_classifier import split_combined_ai_response
from services.document_splitter import (
    detect_document_boundaries,
    group_pages_into_documents,
    validate_and_normalize_segments,
)
from services.json_validator import (
    InvalidJSONResponseError,
    inspect_deed_schema,
    parse_ai_json_response,
)
from services.ocr_engine import (
    extract_text_from_image,
    validate_and_prepare_image,
)
from services.pdf_processor import DEFAULT_MAX_PAGES, DEFAULT_OCR_DPI, extract_pdf_pages
from services.readable_formatter import format_deed_json_to_text
from services.text_cleaner import CleaningOptions, clean_ocr_text

logger = logging.getLogger("ocr_pipeline.multi_doc")

_DEED_SCHEMA_TYPES = ("sale deed", "gift deed", "விற்பனைப் பத்திரம்", "தானப் பத்திரம்")


def _matches_existing_deed_schema(doc_type: str | None) -> bool:
    if not doc_type:
        return False
    norm = doc_type.strip().lower()
    if "not a sale" in norm or "not a gift" in norm:
        return False
    return any(token in norm for token in _DEED_SCHEMA_TYPES)


def _compute_missing_or_unreadable_fields(
    extracted_json: dict[str, Any] | None,
    analysis: dict[str, Any] | None,
    unreadable_pages: list[int] | None = None,
) -> list[str]:
    missing: list[str] = []

    if extracted_json and isinstance(extracted_json, dict):
        for key, val in extracted_json.items():
            if key == "document_type":
                continue
            if val is None or (isinstance(val, str) and val.strip().lower() in {"", "null", "none", "n/a"}):
                label = " ".join(part.capitalize() for part in key.replace("_", " ").split())
                missing.append(label)

    if analysis and isinstance(analysis, dict):
        key_info = analysis.get("key_information") or {}
        if not extracted_json:
            label_map = {
                "names_and_parties": "Names and Parties",
                "dates": "Dates",
                "amounts_and_financial_details": "Amounts and Financial Details",
                "important_clauses": "Important Clauses",
                "requirements_and_conditions": "Requirements and Conditions",
            }
            for key, label in label_map.items():
                if not key_info.get(key):
                    missing.append(f"{label} (not found or not applicable)")

    if unreadable_pages:
        pages_str = ", ".join(str(p) for p in unreadable_pages)
        missing.append(f"Unreadable/blank page(s): {pages_str}")

    return missing


def _format_single_doc_report(doc_result: dict[str, Any]) -> str:
    """Create a human-readable plain-text report for one analyzed document."""
    lines: list[str] = []
    if doc_result.get("document_index") is not None:
        lines.append(f"Document {doc_result['document_index']}:")
    if doc_result.get("page_range_label"):
        lines.append(f"Original PDF Pages: {doc_result['page_range_label']}")
    lines.append(f"Type: {doc_result.get('detected_document_type') or 'Unknown Document'}")

    if doc_result.get("status") == "error":
        lines.append(f"Status: Error — {doc_result.get('error')}")
        return "\n".join(lines)

    if doc_result.get("warnings"):
        lines.append("Warnings:")
        for w in doc_result["warnings"]:
            lines.append(f"  - {w}")

    if doc_result.get("deed_readable_text"):
        lines.append("")
        lines.append("Structured Deed Extraction:")
        lines.append(doc_result["deed_readable_text"])

    if doc_result.get("readable_analysis"):
        lines.append("")
        lines.append(doc_result["readable_analysis"])

    if doc_result.get("missing_or_unreadable_fields"):
        lines.append("")
        lines.append("Missing or Unreadable Information:")
        for item in doc_result["missing_or_unreadable_fields"]:
            lines.append(f"  - {item}")

    return "\n".join(lines)


def _format_combined_report(filename: str, documents: list[dict[str, Any]]) -> str:
    lines: list[str] = [
        f"Uploaded File: {filename}",
        f"Detected Documents: {len(documents)}",
        "=" * 64,
    ]
    for doc in documents:
        lines.append("")
        lines.append(_format_single_doc_report(doc))
        lines.append("-" * 64)
    return "\n".join(lines)


def analyze_individual_document_text(
    doc_text: str,
    provider: Any,
    *,
    document_index: int | None = None,
    page_range_label: str | None = None,
    page_numbers: list[int] | None = None,
    sources: list[str] | None = None,
    detected_type_hint: str | None = None,
    boundary_confidence: float | None = None,
    boundary_uncertain: bool = False,
    boundary_reason: str = "",
    unreadable_pages: list[int] | None = None,
    page_warnings: list[str] | None = None,
    traceable_text: str | None = None,
    run_cleaning: bool = True,
    cleaning_options: CleaningOptions | None = None,
) -> dict[str, Any]:
    """Run cleaning, classification, extraction, analysis & recommendations for ONE document only."""
    start = time.perf_counter()
    warnings: list[str] = list(page_warnings or [])
    if boundary_uncertain:
        warnings.append(
            "Document boundary confidence is uncertain — please verify the page range."
        )

    base_meta: dict[str, Any] = {
        "document_index": document_index,
        "page_range_label": page_range_label,
        "page_numbers": list(page_numbers or []),
        "page_count": len(page_numbers) if page_numbers else 1,
        "sources": list(sources or []),
        "detected_type_hint": detected_type_hint,
        "boundary_confidence": boundary_confidence,
        "boundary_uncertain": boundary_uncertain,
        "boundary_reason": boundary_reason,
        "unreadable_pages": list(unreadable_pages or []),
        "raw_text": doc_text,
        "traceable_text": traceable_text if traceable_text is not None else doc_text,
    }

    if not doc_text or not doc_text.strip():
        result = {
            **base_meta,
            "status": "unreadable",
            "detected_document_type": detected_type_hint or "Unreadable Document",
            "cleaned_text": "",
            "cleaning_stats": None,
            "analysis": None,
            "readable_analysis": "",
            "extracted_json": None,
            "deed_readable_text": "",
            "document_recommendation": None,
            "schema_validation": None,
            "missing_or_unreadable_fields": _compute_missing_or_unreadable_fields(None, None, unreadable_pages),
            "warnings": warnings + ["No readable text could be extracted from this document's pages."],
            "error": "No readable text found in these pages.",
            "error_type": "unreadable_document",
            "chunks_processed": 0,
            "model": None,
            "processing_time_ms": round((time.perf_counter() - start) * 1000, 1),
        }
        result["readable_report"] = _format_single_doc_report(result)
        return result

    # 1. Reuse existing Stage 1 OCR text cleaner
    cleaning_stats = None
    working_text = doc_text
    if run_cleaning:
        try:
            clean_res = clean_ocr_text(doc_text, options=cleaning_options or CleaningOptions())
            candidate = (clean_res.get("cleaned_text") or "").strip()
            # Safety guard: if cleaning removed virtually everything, fall back to raw text
            if len(candidate) >= 20 or len(candidate) >= len(doc_text.strip()) * 0.3:
                working_text = candidate
                cleaning_stats = clean_res.get("stats")
            else:
                warnings.append("Text cleaning removed too much content; used original extracted text for AI analysis.")
        except Exception as exc:
            logger.warning("Text cleaning failed for document %s: %s", document_index, exc)
            warnings.append(f"Text cleaning skipped due to error: {exc}")

    # 2. Reuse existing AI Document Analyzer & Supporting Document Recommender
    try:
        analysis_result = analyze_document_and_recommend(working_text, provider)
        analysis = analysis_result["analysis"]
        readable_analysis = analysis_result["readable_text"]
        chunks_processed = analysis_result["chunks_processed"]
        model_used = analysis_result["model"]
        detected_type = analysis.get("detected_document_type") or detected_type_hint or "Unknown Document"
    except UnreadableDocumentError as exc:
        result = {
            **base_meta,
            "status": "unreadable",
            "detected_document_type": detected_type_hint or "Unreadable Document",
            "cleaned_text": working_text,
            "cleaning_stats": cleaning_stats,
            "analysis": None,
            "readable_analysis": "",
            "extracted_json": None,
            "deed_readable_text": "",
            "document_recommendation": None,
            "schema_validation": None,
            "missing_or_unreadable_fields": _compute_missing_or_unreadable_fields(None, None, unreadable_pages),
            "warnings": warnings,
            "error": str(exc),
            "error_type": "unreadable_document",
            "chunks_processed": 0,
            "model": None,
            "processing_time_ms": round((time.perf_counter() - start) * 1000, 1),
        }
        result["readable_report"] = _format_single_doc_report(result)
        return result
    except AIProviderNotConfiguredError:
        raise
    except (AIProviderError, InvalidJSONResponseError) as exc:
        result = {
            **base_meta,
            "status": "error",
            "detected_document_type": detected_type_hint or "Unknown Document",
            "cleaned_text": working_text,
            "cleaning_stats": cleaning_stats,
            "analysis": None,
            "readable_analysis": "",
            "extracted_json": None,
            "deed_readable_text": "",
            "document_recommendation": None,
            "schema_validation": None,
            "missing_or_unreadable_fields": _compute_missing_or_unreadable_fields(None, None, unreadable_pages),
            "warnings": warnings,
            "error": str(exc),
            "error_type": getattr(exc, "error_type", "invalid_json"),
            "chunks_processed": 0,
            "model": None,
            "processing_time_ms": round((time.perf_counter() - start) * 1000, 1),
        }
        result["readable_report"] = _format_single_doc_report(result)
        return result

    # 3. For Sale Deed / Gift Deed, ALSO reuse existing 13-key structured extraction schema!
    extracted_json: dict[str, Any] | None = None
    deed_readable_text = ""
    doc_recommendation: dict[str, Any] | None = None
    schema_validation: dict[str, Any] | None = None

    if _matches_existing_deed_schema(detected_type) or _matches_existing_deed_schema(detected_type_hint):
        try:
            raw_json_output, json_model = provider.generate_json(working_text)
            parsed_json = parse_ai_json_response(raw_json_output)
            extracted_data, doc_rec = split_combined_ai_response(parsed_json)
            doc_recommendation = doc_rec
            if extracted_data is not None:
                extracted_json = extracted_data
                schema_validation = inspect_deed_schema(extracted_data)
                deed_readable_text = format_deed_json_to_text(extracted_data)
                model_used = json_model or model_used
        except AIProviderNotConfiguredError:
            raise
        except Exception as exc:
            logger.warning("Structured deed extraction skipped/failed for document %s: %s", document_index, exc)
            warnings.append(
                f"Detailed 13-field deed extraction could not be completed ({exc}); general AI analysis is still available."
            )

    missing_fields = _compute_missing_or_unreadable_fields(extracted_json, analysis, unreadable_pages)

    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    result = {
        **base_meta,
        "status": "analyzed",
        "detected_document_type": detected_type,
        "cleaned_text": working_text,
        "cleaning_stats": cleaning_stats,
        "analysis": analysis,
        "readable_analysis": readable_analysis,
        "extracted_json": extracted_json,
        "deed_readable_text": deed_readable_text,
        "document_recommendation": doc_recommendation,
        "schema_validation": schema_validation,
        "missing_or_unreadable_fields": missing_fields,
        "warnings": warnings,
        "error": None,
        "error_type": None,
        "chunks_processed": chunks_processed,
        "model": model_used,
        "processing_time_ms": elapsed_ms,
    }
    result["readable_report"] = _format_single_doc_report(result)
    return result


def analyze_grouped_documents(
    grouped_docs: list[dict[str, Any]],
    provider: Any,
    *,
    run_cleaning: bool = True,
    max_workers: int = 1,
) -> list[dict[str, Any]]:
    """Analyze every grouped document independently, preserving exact document order."""
    if not grouped_docs:
        return []

    def _run_one(doc: dict[str, Any]) -> dict[str, Any]:
        return analyze_individual_document_text(
            doc["combined_text"],
            provider,
            document_index=doc["document_index"],
            page_range_label=doc["page_range_label"],
            page_numbers=doc["page_numbers"],
            sources=doc["sources"],
            detected_type_hint=doc.get("detected_type_hint"),
            boundary_confidence=doc.get("confidence"),
            boundary_uncertain=bool(doc.get("uncertain", False)),
            boundary_reason=doc.get("boundary_reason") or "",
            unreadable_pages=doc.get("unreadable_pages"),
            page_warnings=doc.get("page_warnings"),
            traceable_text=doc.get("traceable_text"),
            run_cleaning=run_cleaning,
        )

    workers = max(1, min(int(max_workers or 1), len(grouped_docs)))
    if workers == 1 or len(grouped_docs) == 1:
        return [_run_one(doc) for doc in grouped_docs]

    results: dict[int, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(_run_one, doc): doc["document_index"] for doc in grouped_docs}
        for future in as_completed(future_map):
            doc_idx = future_map[future]
            results[doc_idx] = future.result()

    return [results[doc["document_index"]] for doc in grouped_docs]


def inspect_pdf_documents(
    pdf_bytes: bytes,
    filename: str,
    provider: Any | None = None,
    *,
    password: str | None = None,
    ocr_dpi: int = DEFAULT_OCR_DPI,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> dict[str, Any]:
    """Extract all PDF pages and detect document boundaries without running full AI analysis yet."""
    start = time.perf_counter()
    extraction = extract_pdf_pages(
        pdf_bytes,
        provider=provider,
        password=password,
        filename=filename,
        ocr_dpi=ocr_dpi,
        max_pages=max_pages,
    )
    boundary = detect_document_boundaries(extraction["pages"], provider=provider)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)

    all_warnings = _dedupe(extraction["warnings"] + boundary["warnings"])
    return {
        "filename": filename,
        "page_count": extraction["page_count"],
        "detected_document_count": len(boundary["segments"]),
        "boundary_method": boundary["boundary_method"],
        "segments": boundary["segments"],
        "pages": extraction["pages"],
        "warnings": all_warnings,
        "ocr_engines_used": extraction["ocr_engines_used"],
        "digital_page_count": extraction["digital_page_count"],
        "ocr_page_count": extraction["ocr_page_count"],
        "mixed_page_count": extraction["mixed_page_count"],
        "unreadable_page_count": extraction["unreadable_page_count"],
        "processing_time_ms": elapsed_ms,
    }


def analyze_pdf_documents(
    pdf_bytes: bytes,
    filename: str,
    provider: Any,
    *,
    password: str | None = None,
    custom_segments: list[dict[str, Any]] | None = None,
    run_cleaning: bool = True,
    ocr_dpi: int = DEFAULT_OCR_DPI,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_workers: int = 1,
    save_to_library: bool = True,
    library_dir: Any | None = None,
) -> dict[str, Any]:
    """End-to-end multi-document PDF upload, boundary splitting, AI analysis, and Doc Library PDF saving."""
    start = time.perf_counter()
    extraction = extract_pdf_pages(
        pdf_bytes,
        provider=provider,
        password=password,
        filename=filename,
        ocr_dpi=ocr_dpi,
        max_pages=max_pages,
    )

    if custom_segments:
        segments, seg_warnings = validate_and_normalize_segments(custom_segments, extraction["page_count"])
        boundary_method = "manual"
    else:
        boundary = detect_document_boundaries(extraction["pages"], provider=provider)
        segments = boundary["segments"]
        seg_warnings = boundary["warnings"]
        boundary_method = boundary["boundary_method"]

    grouped = group_pages_into_documents(extraction["pages"], segments)
    analyzed_docs = analyze_grouped_documents(
        grouped,
        provider,
        run_cleaning=run_cleaning,
        max_workers=max_workers,
    )

    library_summary: dict[str, Any] = {
        "saved_documents": [],
        "saved_count": 0,
        "failed_count": 0,
        "all_saved": False,
        "errors": [],
        "per_doc_results": {},
    }
    if save_to_library and analyzed_docs:
        library_summary = generate_and_save_individual_pdfs(
            pdf_bytes,
            filename,
            analyzed_docs,
            base_dir=library_dir,
        )
        per_doc = library_summary.get("per_doc_results") or {}
        for doc in analyzed_docs:
            d_idx = doc.get("document_index")
            if d_idx in per_doc:
                doc["library_document"] = per_doc[d_idx]

    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    all_warnings = _dedupe(extraction["warnings"] + seg_warnings + list(library_summary.get("errors") or []))

    return {
        "upload_type": "pdf",
        "filename": filename,
        "page_count": extraction["page_count"],
        "detected_document_count": len(analyzed_docs),
        "boundary_method": boundary_method,
        "segments": segments,
        "pages": extraction["pages"],
        "documents": analyzed_docs,
        "consolidated_document": None,
        "library_documents": library_summary["saved_documents"],
        "library_saved_count": library_summary["saved_count"],
        "library_failed_count": library_summary["failed_count"],
        "library_all_saved": library_summary["all_saved"],
        "library_errors": library_summary["errors"],
        "warnings": all_warnings,
        "ocr_engines_used": extraction["ocr_engines_used"],
        "digital_page_count": extraction["digital_page_count"],
        "ocr_page_count": extraction["ocr_page_count"],
        "mixed_page_count": extraction["mixed_page_count"],
        "unreadable_page_count": extraction["unreadable_page_count"],
        "provider": getattr(provider, "name", None),
        "provider_name": getattr(provider, "display_name", None),
        "combined_report": _format_combined_report(filename, analyzed_docs),
        "processing_time_ms": elapsed_ms,
    }


def reanalyze_pdf_with_segments(
    pages: list[dict[str, Any]],
    custom_segments: list[dict[str, Any]],
    filename: str,
    provider: Any,
    *,
    run_cleaning: bool = True,
    max_workers: int = 1,
) -> dict[str, Any]:
    """Re-analyze already-extracted PDF pages using user-corrected document boundaries (no re-OCR)."""
    start = time.perf_counter()
    # Sort pages strictly by page_number to guarantee order
    ordered_pages = sorted(pages, key=lambda p: int(p.get("page_number", 0)))
    total_pages = len(ordered_pages)
    segments, seg_warnings = validate_and_normalize_segments(custom_segments, total_pages)
    grouped = group_pages_into_documents(ordered_pages, segments)
    analyzed_docs = analyze_grouped_documents(
        grouped,
        provider,
        run_cleaning=run_cleaning,
        max_workers=max_workers,
    )
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)

    return {
        "upload_type": "pdf",
        "filename": filename,
        "page_count": total_pages,
        "detected_document_count": len(analyzed_docs),
        "boundary_method": "manual",
        "segments": segments,
        "pages": ordered_pages,
        "documents": analyzed_docs,
        "warnings": seg_warnings,
        "provider": getattr(provider, "name", None),
        "provider_name": getattr(provider, "display_name", None),
        "combined_report": _format_combined_report(filename, analyzed_docs),
        "processing_time_ms": elapsed_ms,
    }


def analyze_image_document(
    image_bytes: bytes,
    filename: str,
    provider: Any,
    *,
    run_cleaning: bool = True,
) -> dict[str, Any]:
    """Validate an uploaded JPG/JPEG/PNG image, run OCR, and analyze it independently."""
    start = time.perf_counter()
    prepared_bytes, mime_type, dimensions = validate_and_prepare_image(image_bytes, filename=filename)
    ocr_result = extract_text_from_image(
        image_bytes=prepared_bytes,
        mime_type=mime_type,
        provider=provider,
        page_label=filename or "Uploaded Image",
    )

    page_warnings = [ocr_result["warning"]] if ocr_result.get("warning") else []
    unreadable_pages = [] if ocr_result["readable"] else [1]

    doc_result = analyze_individual_document_text(
        ocr_result["text"],
        provider,
        document_index=1,
        page_range_label="Image",
        page_numbers=[1],
        sources=["image_ocr"],
        boundary_confidence=1.0 if ocr_result["readable"] else 0.4,
        boundary_uncertain=False,
        unreadable_pages=unreadable_pages,
        page_warnings=page_warnings,
        traceable_text=ocr_result["text"],
        run_cleaning=run_cleaning,
    )

    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    return {
        "upload_type": "image",
        "filename": filename,
        "image_info": {
            "mime_type": mime_type,
            "width": dimensions["width"],
            "height": dimensions["height"],
        },
        "ocr_engine": ocr_result["engine"],
        "ocr_model": ocr_result["model"],
        "page_count": 1,
        "detected_document_count": 1,
        "documents": [doc_result],
        "warnings": page_warnings,
        "provider": getattr(provider, "name", None),
        "provider_name": getattr(provider, "display_name", None),
        "combined_report": _format_combined_report(filename, [doc_result]),
        "processing_time_ms": elapsed_ms,
    }


def _dedupe(items: list[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        if item and item not in out:
            out.append(item)
    return out
