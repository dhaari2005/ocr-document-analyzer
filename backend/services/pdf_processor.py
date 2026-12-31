"""PDF validation, page-wise digital + OCR extraction, and logical/physical splitting.

Handles:
  - Digital PDFs (fast native text extraction via PyMuPDF)
  - Scanned PDFs (renders pages to PNG and runs pluggable OCR)
  - Mixed-content PDFs (digital extraction + OCR fallback/merge per page)
  - Corrupted PDFs (clear error)
  - Password-protected PDFs (clear error, supports optional password retry)
  - Unreadable / blank pages (preserved with warning — NEVER silently skipped)
"""

from __future__ import annotations

import logging
import re
from typing import Any

import pymupdf  # PyMuPDF

from services.ocr_engine import OCRUnavailableError, extract_text_from_image

logger = logging.getLogger("ocr_pipeline.pdf_processor")

DEFAULT_OCR_DPI = 180
DEFAULT_MAX_PAGES = 200
_MIN_DIGITAL_READABLE_CHARS = 35
_IMAGE_AREA_MIXED_THRESHOLD = 0.25
_ALNUM_OR_INDIC_RE = re.compile(r"[A-Za-z0-9\u0B80-\u0BFF\u0900-\u097F]")


class PDFProcessingError(RuntimeError):
    """Raised for invalid, corrupted, encrypted, or unprocessable PDFs."""

    def __init__(self, message: str, error_type: str = "pdf_error", status_code: int = 400):
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code


def _readable_char_count(text: str) -> int:
    return len(_ALNUM_OR_INDIC_RE.findall(text or ""))


def _looks_garbled_text(text: str) -> bool:
    """Detect broken PDF font-encoding / mojibake where OCR yields better text."""
    stripped = (text or "").strip()
    if not stripped:
        return True
    readable = _readable_char_count(stripped)
    if readable == 0:
        return True
    # High ratio of replacement characters or control glyphs indicates broken ToUnicode maps
    replacement_count = stripped.count("\ufffd")
    if replacement_count >= 5 and replacement_count / max(len(stripped), 1) > 0.05:
        return True
    return False


def _page_image_coverage(page: pymupdf.Page) -> tuple[int, float]:
    """Return (image_count, approximate largest-image/total-image coverage ratio)."""
    images = page.get_images(full=True)
    if not images:
        return 0, 0.0

    page_area = float(max(page.rect.width * page.rect.height, 1.0))
    covered = 0.0
    try:
        for info in page.get_image_info(xrefs=False):
            bbox = info.get("bbox")
            if bbox and len(bbox) == 4:
                w = max(0.0, float(bbox[2]) - float(bbox[0]))
                h = max(0.0, float(bbox[3]) - float(bbox[1]))
                covered += w * h
    except Exception:
        # If image bbox inspection fails, conservatively assume significant image presence
        return len(images), 0.5

    return len(images), min(1.0, covered / page_area)


def _merge_digital_and_ocr_text(digital_text: str, ocr_text: str) -> str:
    """Combine digital text and OCR text on mixed pages without duplicating identical lines."""
    dig = (digital_text or "").strip()
    ocr = (ocr_text or "").strip()
    if not dig:
        return ocr
    if not ocr:
        return dig

    dig_readable = _readable_char_count(dig)
    ocr_readable = _readable_char_count(ocr)
    # If OCR recovered substantially more text (e.g., scanned table/body with digital stamp)
    if ocr_readable > dig_readable * 1.4:
        existing_norm = {re.sub(r"\s+", " ", line).strip().lower() for line in ocr.splitlines() if line.strip()}
        extras = [
            line for line in dig.splitlines()
            if line.strip() and re.sub(r"\s+", " ", line).strip().lower() not in existing_norm
        ]
        if extras:
            return f"{ocr}\n\n" + "\n".join(extras)
        return ocr

    existing_norm = {re.sub(r"\s+", " ", line).strip().lower() for line in dig.splitlines() if line.strip()}
    extras = [
        line for line in ocr.splitlines()
        if line.strip() and re.sub(r"\s+", " ", line).strip().lower() not in existing_norm
    ]
    if extras:
        return f"{dig}\n\n" + "\n".join(extras)
    return dig


def _open_pdf(pdf_bytes: bytes, password: str | None = None, filename: str = "") -> pymupdf.Document:
    """Open and validate a PDF buffer, distinguishing corruption vs encryption."""
    if not pdf_bytes:
        raise PDFProcessingError("Uploaded PDF file is empty.", error_type="empty_pdf", status_code=400)

    if len(pdf_bytes) < 8:
        raise PDFProcessingError(
            "Uploaded file is too small to be a valid PDF document.",
            error_type="corrupted_pdf",
            status_code=400,
        )

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        label = f" '{filename}'" if filename else ""
        raise PDFProcessingError(
            f"Unable to open PDF{label}. The file appears to be corrupted or is not a valid PDF.",
            error_type="corrupted_pdf",
            status_code=400,
        ) from exc

    if doc.is_encrypted:
        # First try empty password (some PDFs are permission-locked only)
        auth_ok = doc.authenticate("")
        if not auth_ok and password:
            auth_ok = doc.authenticate(password)
        if not auth_ok:
            doc.close()
            if password:
                raise PDFProcessingError(
                    "The supplied PDF password is incorrect. Please check the password and try again.",
                    error_type="password_protected",
                    status_code=400,
                )
            raise PDFProcessingError(
                "This PDF is password-protected. Please provide the PDF password to analyze its contents.",
                error_type="password_protected",
                status_code=400,
            )

    if doc.page_count <= 0:
        doc.close()
        raise PDFProcessingError(
            "This PDF contains no pages.",
            error_type="empty_pdf",
            status_code=400,
        )

    return doc


def extract_pdf_pages(
    pdf_bytes: bytes,
    provider: Any | None = None,
    password: str | None = None,
    filename: str = "",
    ocr_dpi: int = DEFAULT_OCR_DPI,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> dict[str, Any]:
    """Read and extract text from EVERY page of a PDF in original order.

    Never silently skips a page. Records clear per-page metadata (`source`,
    `readable`, `warning`) so downstream boundary detection and UI remain
    completely transparent and traceable.
    """
    doc = _open_pdf(pdf_bytes, password=password, filename=filename)
    try:
        total_pages = doc.page_count
        if total_pages > max_pages:
            raise PDFProcessingError(
                f"This PDF has {total_pages} pages, exceeding the configured limit of {max_pages} pages.",
                error_type="too_many_pages",
                status_code=413,
            )

        pages: list[dict[str, Any]] = []
        warnings: list[str] = []
        ocr_engines_used: set[str] = set()
        digital_count = 0
        ocr_count = 0
        mixed_count = 0
        unreadable_count = 0
        ocr_unavailable_message: str | None = None

        zoom = max(1.0, float(ocr_dpi) / 72.0)
        matrix = pymupdf.Matrix(zoom, zoom)

        for index in range(total_pages):
            page_number = index + 1
            page_warning: str | None = None
            page_text = ""
            source = "digital"
            readable = False

            try:
                page = doc.load_page(index)
                digital_text = (page.get_text("text") or "").strip()
                digital_readable = _readable_char_count(digital_text)
                garbled = _looks_garbled_text(digital_text)
                image_count, image_coverage = _page_image_coverage(page)

                needs_ocr = (
                    digital_readable < _MIN_DIGITAL_READABLE_CHARS
                    or garbled
                    or (image_count > 0 and image_coverage >= _IMAGE_AREA_MIXED_THRESHOLD and digital_readable < 600)
                )

                if not needs_ocr:
                    page_text = digital_text
                    source = "digital"
                    readable = True
                    digital_count += 1
                elif image_count == 0 and digital_readable == 0:
                    # True blank page (no text, no images)
                    page_text = ""
                    source = "blank"
                    readable = False
                    page_warning = f"Page {page_number} appears blank or contains no extractable text or images."
                    unreadable_count += 1
                else:
                    # Scanned or mixed page -> render to PNG and run OCR
                    pixmap = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csRGB, alpha=False)
                    png_bytes = pixmap.tobytes("png")

                    try:
                        ocr_result = extract_text_from_image(
                            image_bytes=png_bytes,
                            mime_type="image/png",
                            provider=provider,
                            page_label=f"Page {page_number} of {total_pages}",
                        )
                        ocr_text = ocr_result["text"]
                        if ocr_result["engine"] != "none":
                            ocr_engines_used.add(ocr_result["engine"])

                        if digital_readable >= _MIN_DIGITAL_READABLE_CHARS and not garbled:
                            page_text = _merge_digital_and_ocr_text(digital_text, ocr_text)
                            source = "mixed"
                            mixed_count += 1
                        else:
                            page_text = ocr_text
                            source = "ocr"
                            ocr_count += 1

                        readable = _readable_char_count(page_text) >= 15
                        if not readable:
                            page_warning = ocr_result.get("warning") or (
                                f"Page {page_number} could not be read clearly via OCR."
                            )
                            unreadable_count += 1
                    except OCRUnavailableError as exc:
                        ocr_unavailable_message = str(exc)
                        # Preserve any partial digital text rather than dropping the page silently
                        if digital_readable > 0 and not garbled:
                            page_text = digital_text
                            source = "digital"
                            readable = digital_readable >= 15
                            page_warning = (
                                f"Page {page_number} has embedded images requiring OCR, but no OCR engine is available. "
                                "Only embedded digital text was extracted."
                            )
                            if readable:
                                digital_count += 1
                            else:
                                unreadable_count += 1
                        else:
                            page_text = ""
                            source = "unreadable"
                            readable = False
                            page_warning = (
                                f"Page {page_number} is scanned/image-based and requires OCR, "
                                "but no OCR engine is currently available."
                            )
                            unreadable_count += 1
            except Exception as exc:
                logger.exception("Error extracting page %s", page_number)
                page_text = ""
                source = "unreadable"
                readable = False
                page_warning = f"Page {page_number} encountered a read error: {exc}"
                unreadable_count += 1

            if page_warning:
                warnings.append(page_warning)

            pages.append(
                {
                    "page_number": page_number,
                    "text": page_text,
                    "source": source,
                    "readable": readable,
                    "char_count": len(page_text),
                    "warning": page_warning,
                }
            )

        if ocr_unavailable_message and readable_pages_count(pages) == 0:
            raise PDFProcessingError(
                ocr_unavailable_message,
                error_type="ocr_unavailable",
                status_code=400,
            )

        return {
            "page_count": total_pages,
            "pages": pages,
            "warnings": warnings,
            "ocr_engines_used": sorted(ocr_engines_used),
            "digital_page_count": digital_count,
            "ocr_page_count": ocr_count,
            "mixed_page_count": mixed_count,
            "unreadable_page_count": unreadable_count,
        }
    finally:
        doc.close()


def readable_pages_count(pages: list[dict[str, Any]]) -> int:
    return sum(1 for p in pages if p.get("readable"))


def split_pdf_bytes_for_pages(
    pdf_bytes: bytes,
    page_numbers: list[int],
    password: str | None = None,
) -> bytes:
    """Create a standalone PDF byte buffer containing the specified 1-indexed pages."""
    source_doc = _open_pdf(pdf_bytes, password=password)
    target_doc = pymupdf.open()
    try:
        for pn in page_numbers:
            idx = pn - 1
            if 0 <= idx < source_doc.page_count:
                target_doc.insert_pdf(source_doc, from_page=idx, to_page=idx)
        return target_doc.tobytes(garbage=3, deflate=True)
    finally:
        target_doc.close()
        source_doc.close()
