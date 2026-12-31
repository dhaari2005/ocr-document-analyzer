"""AI-Processed PDF Generation & Local Doc Library Service.

Note: `D:\\ocr` does not ship with a pre-existing database or Doc Library, so this module
provides a lightweight, persistent, thread-safe local Doc Library inside
`backend/data/doc_library/` (configurable via `DOC_LIBRARY_DIR`):
  - `files/` stores **newly generated AI-processed PDFs** (cleaned OCR text, extracted
    fields, structured JSON, missing/unreadable notes, AI analysis, and supporting docs).
    It does NOT save unchanged copies of original PDF pages as processed output.
  - `originals/` stores the untouched **original uploaded PDF** separately so users can
    always reference, view, or download the source file independently.
  - `library_index.json` stores document metadata and traceability links atomically.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from services.processed_pdf_generator import (
    generate_individual_result_pdf_bytes,
    generate_results_export_pdf_bytes,
)

logger = logging.getLogger("ocr_pipeline.doc_library")

_DEFAULT_LIBRARY_DIR = Path(__file__).resolve().parent.parent / "data" / "doc_library"
_INDEX_FILENAME = "library_index.json"
_FILES_SUBDIR = "files"
_ORIGINALS_SUBDIR = "originals"
_LOCK = threading.Lock()

_INVALID_FILENAME_CHARS_RE = re.compile(r"[^A-Za-z0-9]+")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _resolve_dirs(base_dir: Path | str | None = None) -> tuple[Path, Path, Path, Path]:
    root = Path(base_dir).resolve() if base_dir else _DEFAULT_LIBRARY_DIR.resolve()
    files_dir = root / _FILES_SUBDIR
    originals_dir = root / _ORIGINALS_SUBDIR
    index_path = root / _INDEX_FILENAME
    files_dir.mkdir(parents=True, exist_ok=True)
    originals_dir.mkdir(parents=True, exist_ok=True)
    return root, files_dir, originals_dir, index_path


def _read_index(index_path: Path) -> list[dict[str, Any]]:
    if not index_path.exists():
        return []
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("documents"), list):
            return data["documents"]
        if isinstance(data, list):
            return data
    except Exception as exc:
        logger.warning("Failed to read Doc Library index at %s: %s", index_path, exc)
    return []


def _write_index(index_path: Path, documents: list[dict[str, Any]]) -> None:
    index_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 2,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "documents": documents,
    }
    tmp_path = index_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, index_path)


def _build_safe_original_filename(original_filename: str) -> str:
    base = os.path.basename((original_filename or "uploaded.pdf").strip()) or "uploaded.pdf"
    stem, _ext = os.path.splitext(base)
    clean_stem = _INVALID_FILENAME_CHARS_RE.sub("_", stem).strip("_")[:64] or "uploaded"
    return f"{clean_stem}.pdf"


def _save_original_pdf(originals_dir: Path, upload_sha256: str, original_filename: str, pdf_bytes: bytes) -> str:
    """Persist the untouched original PDF separately (deduplicated by SHA-256)."""
    safe_name = _build_safe_original_filename(original_filename)
    stored_name = f"{upload_sha256}_{safe_name}"
    target = originals_dir / stored_name
    if not target.is_file() or target.stat().st_size <= 0:
        target.write_bytes(pdf_bytes)
    return stored_name


def _public_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Return client-safe metadata (never exposing internal disk paths)."""
    doc_id = str(entry.get("id") or "")
    sha = str(entry.get("original_pdf_sha256") or "")
    return {
        "id": doc_id,
        "filename": entry.get("filename"),
        "document_type": entry.get("document_type"),
        "document_index": entry.get("document_index"),
        "content_kind": entry.get("content_kind", "ai_processed_pdf"),
        "is_ai_processed": bool(entry.get("is_ai_processed", True)),
        "original_pdf_name": entry.get("original_pdf_name"),
        "original_pdf_sha256": sha,
        "original_pdf_view_url": f"/api/library/originals/{sha}/file" if sha else None,
        "original_pdf_download_url": f"/api/library/originals/{sha}/file?download=1" if sha else None,
        "page_numbers": entry.get("page_numbers") or [],
        "page_range_label": entry.get("page_range_label"),
        "page_count": entry.get("page_count"),
        "detected_document_count": entry.get("detected_document_count"),
        "analyzed_count": entry.get("analyzed_count"),
        "failed_count": entry.get("failed_count"),
        "is_consolidated": bool(entry.get("is_consolidated", False)),
        "documents_overview": entry.get("documents_overview") or [],
        "size_bytes": entry.get("size_bytes", 0),
        "created_at": entry.get("created_at"),
        "boundary_uncertain": bool(entry.get("boundary_uncertain", False)),
        "analysis_status": entry.get("analysis_status"),
        "model": entry.get("model"),
        "purpose": entry.get("purpose"),
        "has_deed_schema": bool(entry.get("has_deed_schema", False)),
        "supporting_doc_counts": entry.get("supporting_doc_counts") or {},
        "cleaning_stats": entry.get("cleaning_stats"),
        "status": entry.get("status", "saved"),
        "view_url": f"/api/library/documents/{doc_id}/file",
        "download_url": f"/api/library/documents/{doc_id}/file?download=1",
    }


def _extract_analysis_summary(doc: dict[str, Any]) -> dict[str, Any]:
    analysis = doc.get("analysis") if isinstance(doc.get("analysis"), dict) else {}
    return {
        "purpose": analysis.get("document_purpose") or "",
        "has_deed_schema": bool(doc.get("extracted_json")),
        "supporting_doc_counts": {
            "required": len(analysis.get("required_supporting_documents") or []),
            "recommended": len(analysis.get("recommended_supporting_documents") or []),
            "optional": len(analysis.get("optional_supporting_documents") or []),
        },
    }


def build_individual_pdf_filename(
    document_type: str | None,
    document_index: int,
    used_filenames: set[str],
) -> str:
    """Build meaningful collision-free filenames like Sale_Deed.pdf, Gift_Deed.pdf, Sale_Deed_2.pdf."""
    text = (document_type or "").strip()
    if not text or text.lower() in {"unknown", "unknown document", "document", "unreadable document"}:
        stem = f"Document_{document_index}"
    else:
        stem = _INVALID_FILENAME_CHARS_RE.sub("_", text).strip("_")[:56].rstrip("_") or f"Document_{document_index}"

    candidate = f"{stem}.pdf"
    if candidate.lower() not in used_filenames:
        used_filenames.add(candidate.lower())
        return candidate

    counter = 2
    while True:
        candidate = f"{stem}_{counter}.pdf"
        if candidate.lower() not in used_filenames:
            used_filenames.add(candidate.lower())
            return candidate
        counter += 1


def generate_and_save_individual_pdfs(
    pdf_bytes: bytes,
    original_filename: str,
    analyzed_docs: list[dict[str, Any]],
    *,
    base_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Generate and save a SEPARATE AI-processed PDF for EVERY detected document in Doc Library.

    Each PDF contains strictly the 8 readable final analysis sections of its own document
    (zero raw JSON, zero original PDF pages, zero raw/cleaned OCR text, zero cross-document mixing).
    Preserves the untouched original uploaded PDF separately under `originals/`.
    """
    if not pdf_bytes or not analyzed_docs:
        return {
            "saved_documents": [],
            "saved_count": 0,
            "failed_count": 1,
            "all_saved": False,
            "errors": ["No PDF content or detected documents available to generate individual PDFs."],
            "per_doc_results": {},
            "original_pdf_sha256": None,
        }

    upload_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    _, files_dir, originals_dir, index_path = _resolve_dirs(base_dir)
    used_filenames: set[str] = set()

    saved_documents: list[dict[str, Any]] = []
    errors: list[str] = []
    per_doc_results: dict[int, dict[str, Any]] = {}

    with _LOCK:
        original_stored_name = _save_original_pdf(originals_dir, upload_sha256, original_filename, pdf_bytes)
        index_docs = _read_index(index_path)
        modified = False

        for doc in analyzed_docs:
            doc_idx = int(doc.get("document_index") or (len(saved_documents) + 1))
            page_numbers = [int(p) for p in (doc.get("page_numbers") or []) if int(p) > 0]
            page_range_label = str(doc.get("page_range_label") or (str(page_numbers[0]) if page_numbers else ""))
            doc_type = (
                str(doc.get("detected_document_type") or doc.get("detected_type_hint") or "").strip()
                or f"Document {doc_idx}"
            )
            display_filename = build_individual_pdf_filename(doc_type, doc_idx, used_filenames)

            # Deduplicate identical upload + page range + document type
            existing = next(
                (
                    item
                    for item in index_docs
                    if item.get("original_pdf_sha256") == upload_sha256
                    and item.get("content_kind") == "individual_analysis_pdf"
                    and item.get("page_numbers") == page_numbers
                    and str(item.get("document_type") or "").strip().lower() == doc_type.lower()
                ),
                None,
            )
            if existing:
                stored_name = existing.get("stored_filename") or ""
                existing_path = files_dir / stored_name
                if stored_name and existing_path.is_file() and existing_path.stat().st_size > 0:
                    pub = _public_entry(existing)
                    pub["deduplicated"] = True
                    pub["original_pdf_available"] = (originals_dir / original_stored_name).is_file()
                    saved_documents.append(pub)
                    per_doc_results[doc_idx] = pub
                    continue

            try:
                ind_bytes = generate_individual_result_pdf_bytes(
                    doc,
                    original_filename=original_filename,
                )
                if not ind_bytes or not ind_bytes.startswith(b"%PDF"):
                    raise RuntimeError("Generated individual PDF buffer was invalid or empty.")

                doc_id = uuid.uuid4().hex
                stored_filename = f"{doc_id}_{display_filename}"
                target_path = files_dir / stored_filename
                target_path.write_bytes(ind_bytes)

                if not target_path.is_file() or target_path.stat().st_size <= 0:
                    raise RuntimeError("Saved individual PDF could not be verified on disk.")

                summary = _extract_analysis_summary(doc)
                entry: dict[str, Any] = {
                    "id": doc_id,
                    "filename": display_filename,
                    "stored_filename": stored_filename,
                    "content_kind": "individual_analysis_pdf",
                    "is_ai_processed": True,
                    "is_consolidated": False,
                    "document_type": doc_type,
                    "document_index": doc_idx,
                    "original_pdf_name": original_filename,
                    "original_pdf_sha256": upload_sha256,
                    "original_stored_filename": original_stored_name,
                    "page_numbers": page_numbers,
                    "page_range_label": page_range_label or str(doc_idx),
                    "page_count": len(page_numbers) or 1,
                    "size_bytes": target_path.stat().st_size,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "boundary_uncertain": bool(doc.get("boundary_uncertain", False)),
                    "analysis_status": doc.get("status") or "analyzed",
                    "model": doc.get("model"),
                    "purpose": summary["purpose"],
                    "has_deed_schema": summary["has_deed_schema"],
                    "supporting_doc_counts": summary["supporting_doc_counts"],
                    "status": "saved",
                }
                index_docs.append(entry)
                modified = True

                pub = _public_entry(entry)
                pub["deduplicated"] = False
                pub["original_pdf_available"] = (originals_dir / original_stored_name).is_file()
                saved_documents.append(pub)
                per_doc_results[doc_idx] = pub
            except Exception as exc:
                logger.exception("Failed generating individual PDF for Document %s (%s)", doc_idx, doc_type)
                err_msg = f"Document {doc_idx} ({doc_type}): {exc}"
                errors.append(err_msg)
                per_doc_results[doc_idx] = {
                    "status": "error",
                    "filename": display_filename,
                    "error": err_msg,
                }

        if modified:
            _write_index(index_path, index_docs)

    saved_count = len(saved_documents)
    failed_count = len(errors)
    return {
        "saved_documents": saved_documents,
        "saved_count": saved_count,
        "failed_count": failed_count,
        "all_saved": failed_count == 0 and saved_count == len(analyzed_docs),
        "errors": errors,
        "per_doc_results": per_doc_results,
        "original_pdf_sha256": upload_sha256,
    }


def generate_and_save_consolidated_pdf(
    pdf_bytes: bytes,
    original_filename: str,
    analyzed_docs: list[dict[str, Any]],
    *,
    page_count: int = 0,
    boundary_method: str = "auto",
    warnings: list[str] | None = None,
    provider_name: str | None = None,
    digital_page_count: int = 0,
    ocr_page_count: int = 0,
    mixed_page_count: int = 0,
    unreadable_page_count: int = 0,
    base_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Generate and save ONLY ONE consolidated AI-processed PDF containing ALL document analyses.

    Also preserves the untouched original uploaded PDF separately under `originals/`.
    Deduplicates identical uploads + segment boundaries so re-uploading never creates duplicates.
    """
    if not pdf_bytes or not analyzed_docs:
        return {
            "saved_documents": [],
            "saved_count": 0,
            "failed_count": 1,
            "all_saved": False,
            "errors": ["No PDF content or detected documents available to build consolidated PDF."],
            "consolidated_document": None,
            "original_pdf_sha256": None,
        }

    upload_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    _, files_dir, originals_dir, index_path = _resolve_dirs(base_dir)

    overview: list[dict[str, Any]] = []
    for doc in analyzed_docs:
        overview.append(
            {
                "document_index": int(doc.get("document_index") or 1),
                "document_type": str(doc.get("detected_document_type") or doc.get("detected_type_hint") or "Unknown Document"),
                "page_range_label": str(doc.get("page_range_label") or "1"),
                "page_numbers": [int(p) for p in (doc.get("page_numbers") or [])],
                "status": str(doc.get("status") or "analyzed"),
            }
        )

    # Signature covers exact document grouping so re-uploading identical PDF deduplicates cleanly
    segments_sig = hashlib.sha256(
        json.dumps(overview, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]

    orig_stem, _ = os.path.splitext(os.path.basename((original_filename or "uploaded.pdf").strip()))
    safe_stem = _INVALID_FILENAME_CHARS_RE.sub("_", orig_stem).strip("_")[:56] or "Property_Documents"
    display_filename = f"{safe_stem}_Consolidated_Analysis.pdf"

    analyzed_ok = sum(1 for d in analyzed_docs if d.get("status") == "analyzed")
    failed_docs = len(analyzed_docs) - analyzed_ok
    total_pages = page_count or sum(int(d.get("page_count") or 0) for d in analyzed_docs)

    with _LOCK:
        original_stored_name = _save_original_pdf(originals_dir, upload_sha256, original_filename, pdf_bytes)
        index_docs = _read_index(index_path)

        existing = next(
            (
                item
                for item in index_docs
                if item.get("original_pdf_sha256") == upload_sha256
                and item.get("content_kind") == "consolidated_analysis_pdf"
                and item.get("segments_signature") == segments_sig
            ),
            None,
        )
        if existing:
            stored_name = existing.get("stored_filename") or ""
            existing_path = files_dir / stored_name
            if stored_name and existing_path.is_file() and existing_path.stat().st_size > 0:
                pub = _public_entry(existing)
                pub["deduplicated"] = True
                pub["original_pdf_available"] = (originals_dir / original_stored_name).is_file()
                return {
                    "saved_documents": [pub],
                    "saved_count": 1,
                    "failed_count": 0,
                    "all_saved": True,
                    "errors": [],
                    "consolidated_document": pub,
                    "original_pdf_sha256": upload_sha256,
                }

        try:
            # Export ONLY the exact final processed results shown in the existing UI cards:
            # NO original PDF pages, NO raw/cleaned OCR text, NO extra cover essays or debug/JSON dumps.
            consolidated_bytes = generate_results_export_pdf_bytes(
                filename=original_filename,
                documents=analyzed_docs,
            )
            if not consolidated_bytes or not consolidated_bytes.startswith(b"%PDF"):
                raise RuntimeError("Generated consolidated PDF buffer was invalid or empty.")

            doc_id = uuid.uuid4().hex
            stored_filename = f"{doc_id}_{display_filename}"
            target_path = files_dir / stored_filename
            target_path.write_bytes(consolidated_bytes)

            if not target_path.is_file() or target_path.stat().st_size <= 0:
                raise RuntimeError("Saved consolidated PDF could not be verified on disk.")

            models_used = sorted({str(d.get("model")) for d in analyzed_docs if d.get("model")})
            entry: dict[str, Any] = {
                "id": doc_id,
                "filename": display_filename,
                "stored_filename": stored_filename,
                "content_kind": "consolidated_analysis_pdf",
                "is_ai_processed": True,
                "is_consolidated": True,
                "segments_signature": segments_sig,
                "document_type": f"Consolidated Report ({len(analyzed_docs)} Document{'s' if len(analyzed_docs) != 1 else ''})",
                "document_index": 1,
                "detected_document_count": len(analyzed_docs),
                "analyzed_count": analyzed_ok,
                "failed_count": failed_docs,
                "documents_overview": overview,
                "original_pdf_name": original_filename,
                "original_pdf_sha256": upload_sha256,
                "original_stored_filename": original_stored_name,
                "page_numbers": list(range(1, total_pages + 1)) if total_pages > 0 else [],
                "page_range_label": f"1–{total_pages}" if total_pages > 1 else str(total_pages or 1),
                "page_count": total_pages,
                "size_bytes": target_path.stat().st_size,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "boundary_uncertain": any(bool(d.get("boundary_uncertain", False)) for d in analyzed_docs),
                "analysis_status": "analyzed" if failed_docs == 0 else "partial",
                "model": ", ".join(models_used) if models_used else provider_name,
                "purpose": f"Consolidated AI analysis covering {len(analyzed_docs)} detected document(s).",
                "has_deed_schema": any(bool(d.get("extracted_json")) for d in analyzed_docs),
                "supporting_doc_counts": {
                    "required": sum(len((d.get("analysis") or {}).get("required_supporting_documents") or []) for d in analyzed_docs),
                    "recommended": sum(len((d.get("analysis") or {}).get("recommended_supporting_documents") or []) for d in analyzed_docs),
                    "optional": sum(len((d.get("analysis") or {}).get("optional_supporting_documents") or []) for d in analyzed_docs),
                },
                "status": "saved",
            }
            index_docs.append(entry)
            _write_index(index_path, index_docs)

            pub = _public_entry(entry)
            pub["deduplicated"] = False
            pub["original_pdf_available"] = (originals_dir / original_stored_name).is_file()
            return {
                "saved_documents": [pub],
                "saved_count": 1,
                "failed_count": 0,
                "all_saved": True,
                "errors": [],
                "consolidated_document": pub,
                "original_pdf_sha256": upload_sha256,
            }
        except Exception as exc:
            logger.exception("Failed generating/saving consolidated PDF for %s", original_filename)
            return {
                "saved_documents": [],
                "saved_count": 0,
                "failed_count": 1,
                "all_saved": False,
                "errors": [f"Consolidated PDF generation failed: {exc}"],
                "consolidated_document": None,
                "original_pdf_sha256": upload_sha256,
            }


def save_exported_results_pdf_to_library(
    pdf_bytes: bytes,
    original_filename: str,
    documents: list[dict[str, Any]],
    *,
    base_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Save an exported results-screen PDF into the existing Doc Library (deduplicated)."""
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
        raise ValueError("Cannot save invalid or empty PDF bytes to Doc Library.")

    _, files_dir, _, index_path = _resolve_dirs(base_dir)
    # Hash canonical content (PDF binary embeds timestamps/IDs that differ per render)
    content_sig = hashlib.sha256(
        json.dumps(
            {"filename": original_filename, "documents": documents},
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    orig_stem, _ = os.path.splitext(os.path.basename((original_filename or "analysis").strip()))
    safe_stem = _INVALID_FILENAME_CHARS_RE.sub("_", orig_stem).strip("_")[:56] or "Analysis_Results"
    display_filename = f"{safe_stem}_Analysis_Results.pdf"

    overview: list[dict[str, Any]] = []
    for doc in documents or []:
        if not isinstance(doc, dict):
            continue
        overview.append(
            {
                "document_index": int(doc.get("document_index") or (len(overview) + 1)),
                "document_type": str(doc.get("detected_document_type") or "Unknown Document"),
                "page_range_label": str(doc.get("page_range_label") or "1"),
                "status": str(doc.get("status") or "analyzed"),
            }
        )

    analyzed_ok = sum(1 for d in overview if d["status"] == "analyzed")
    failed_docs = len(overview) - analyzed_ok

    with _LOCK:
        index_docs = _read_index(index_path)
        existing = next(
            (
                item
                for item in index_docs
                if item.get("exported_pdf_sha256") == content_sig
                and item.get("content_kind") == "consolidated_analysis_pdf"
            ),
            None,
        )
        if existing:
            stored_name = existing.get("stored_filename") or ""
            existing_path = files_dir / stored_name
            if stored_name and existing_path.is_file() and existing_path.stat().st_size > 0:
                pub = _public_entry(existing)
                pub["deduplicated"] = True
                return {"document": pub, "deduplicated": True}

        doc_id = uuid.uuid4().hex
        stored_filename = f"{doc_id}_{display_filename}"
        target_path = files_dir / stored_filename
        target_path.write_bytes(pdf_bytes)
        if not target_path.is_file() or target_path.stat().st_size <= 0:
            raise RuntimeError("Saved PDF file could not be verified on disk.")

        entry: dict[str, Any] = {
            "id": doc_id,
            "filename": display_filename,
            "stored_filename": stored_filename,
            "content_kind": "consolidated_analysis_pdf",
            "is_ai_processed": True,
            "is_consolidated": True,
            "exported_pdf_sha256": content_sig,
            "document_type": f"Analysis Results ({len(overview)} Document{'s' if len(overview) != 1 else ''})",
            "document_index": 1,
            "detected_document_count": len(overview),
            "analyzed_count": analyzed_ok,
            "failed_count": failed_docs,
            "documents_overview": overview,
            "original_pdf_name": original_filename,
            "original_pdf_sha256": "",
            "original_stored_filename": "",
            "page_numbers": [],
            "page_range_label": f"{len(overview)} doc{'s' if len(overview) != 1 else ''}",
            "page_count": len(overview),
            "size_bytes": target_path.stat().st_size,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "boundary_uncertain": False,
            "analysis_status": "analyzed" if failed_docs == 0 else "partial",
            "model": "",
            "purpose": f"Exported analysis results for {len(overview)} document(s).",
            "has_deed_schema": False,
            "supporting_doc_counts": {},
            "status": "saved",
        }
        index_docs.append(entry)
        _write_index(index_path, index_docs)
        pub = _public_entry(entry)
        pub["deduplicated"] = False
        return {"document": pub, "deduplicated": False}


def list_library_documents(
    *,
    base_dir: Path | str | None = None,
    search: str | None = None,
    original_pdf_sha256: str | None = None,
) -> list[dict[str, Any]]:
    """Return all saved AI-processed PDFs in the Doc Library, newest first."""
    _, files_dir, originals_dir, index_path = _resolve_dirs(base_dir)
    with _LOCK:
        docs = _read_index(index_path)

    query = (search or "").strip().lower()
    items: list[dict[str, Any]] = []
    for entry in reversed(docs):
        if original_pdf_sha256 and entry.get("original_pdf_sha256") != original_pdf_sha256:
            continue
        if query:
            haystack = " ".join(
                str(entry.get(k) or "")
                for k in ("filename", "document_type", "original_pdf_name", "page_range_label")
            ).lower()
            if query not in haystack:
                continue
        stored_name = entry.get("stored_filename") or ""
        orig_name = entry.get("original_stored_filename") or ""
        pub = _public_entry(entry)
        pub["file_available"] = bool(stored_name) and (files_dir / stored_name).is_file()
        pub["original_pdf_available"] = bool(orig_name) and (originals_dir / orig_name).is_file()
        items.append(pub)
    return items


def get_library_document(doc_id: str, *, base_dir: Path | str | None = None) -> dict[str, Any] | None:
    _, files_dir, originals_dir, index_path = _resolve_dirs(base_dir)
    with _LOCK:
        docs = _read_index(index_path)
    for entry in docs:
        if entry.get("id") == doc_id:
            pub = _public_entry(entry)
            stored_name = entry.get("stored_filename") or ""
            orig_name = entry.get("original_stored_filename") or ""
            pub["file_available"] = bool(stored_name) and (files_dir / stored_name).is_file()
            pub["original_pdf_available"] = bool(orig_name) and (originals_dir / orig_name).is_file()
            return pub
    return None


def resolve_library_file_path(
    doc_id: str,
    *,
    base_dir: Path | str | None = None,
) -> tuple[Path, str] | None:
    """Safely resolve a library document ID to `(absolute_path, download_filename)`."""
    _, files_dir, _, index_path = _resolve_dirs(base_dir)
    with _LOCK:
        docs = _read_index(index_path)

    entry = next((item for item in docs if item.get("id") == doc_id), None)
    if not entry:
        return None
    stored_name = str(entry.get("stored_filename") or "")
    if not stored_name or "/" in stored_name or "\\" in stored_name or ".." in stored_name:
        return None
    target = (files_dir / stored_name).resolve()
    if files_dir.resolve() not in target.parents or not target.is_file():
        return None
    download_name = str(entry.get("filename") or stored_name)
    return target, download_name


def resolve_original_pdf_path(
    sha256: str,
    *,
    base_dir: Path | str | None = None,
) -> tuple[Path, str] | None:
    """Safely resolve an original uploaded PDF SHA-256 to `(absolute_path, original_filename)`."""
    clean_sha = (sha256 or "").strip().lower()
    if not _SHA256_RE.match(clean_sha):
        return None
    _, _, originals_dir, index_path = _resolve_dirs(base_dir)
    with _LOCK:
        docs = _read_index(index_path)

    entry = next((item for item in docs if item.get("original_pdf_sha256") == clean_sha), None)
    if entry and entry.get("original_stored_filename"):
        stored_name = str(entry["original_stored_filename"])
        if "/" not in stored_name and "\\" not in stored_name and ".." not in stored_name:
            target = (originals_dir / stored_name).resolve()
            if originals_dir.resolve() in target.parents and target.is_file():
                return target, str(entry.get("original_pdf_name") or stored_name)

    matches = sorted(originals_dir.glob(f"{clean_sha}_*.pdf"))
    if matches and matches[0].is_file():
        return matches[0].resolve(), matches[0].name.split("_", 1)[-1]
    return None


def delete_library_document(doc_id: str, *, base_dir: Path | str | None = None) -> bool:
    """Delete a saved AI-processed PDF entry and its on-disk file (keeps original if referenced)."""
    _, files_dir, originals_dir, index_path = _resolve_dirs(base_dir)
    with _LOCK:
        docs = _read_index(index_path)
        target_entry = next((item for item in docs if item.get("id") == doc_id), None)
        if not target_entry:
            return False

        remaining = [item for item in docs if item.get("id") != doc_id]
        _write_index(index_path, remaining)

        stored_name = str(target_entry.get("stored_filename") or "")
        if stored_name and "/" not in stored_name and "\\" not in stored_name and ".." not in stored_name:
            file_path = (files_dir / stored_name).resolve()
            if files_dir.resolve() in file_path.parents and file_path.is_file():
                try:
                    file_path.unlink()
                except OSError as exc:
                    logger.warning("Failed deleting library file %s: %s", file_path, exc)

        # Only delete the untouched original PDF if no remaining processed document references it
        orig_sha = target_entry.get("original_pdf_sha256")
        orig_stored = str(target_entry.get("original_stored_filename") or "")
        still_used = any(item.get("original_pdf_sha256") == orig_sha for item in remaining)
        if not still_used and orig_stored and "/" not in orig_stored and "\\" not in orig_stored and ".." not in orig_stored:
            orig_path = (originals_dir / orig_stored).resolve()
            if originals_dir.resolve() in orig_path.parents and orig_path.is_file():
                try:
                    orig_path.unlink()
                except OSError as exc:
                    logger.warning("Failed deleting unreferenced original PDF %s: %s", orig_path, exc)
    return True
