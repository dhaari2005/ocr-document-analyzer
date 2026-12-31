"""Pluggable OCR engine for JPG/JPEG/PNG uploads and scanned/mixed PDF pages.

Execution order (no mocks, no fabricated text):
  1. Existing configured Vision-capable AI provider (Gemini / OpenAI-compatible Qwen-VL)
     when `preferred_engine == "ai"` or when local Tesseract is unavailable.
  2. Local Tesseract OCR (`pytesseract`) when installed on the machine.

When neither is available, raises `OCRUnavailableError` with clear setup guidance.
"""

from __future__ import annotations

import io
import logging
import re
import shutil
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from ai_service.base import AIProviderError, AIProviderNotConfiguredError

logger = logging.getLogger("ocr_pipeline.ocr_engine")

SUPPORTED_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png"})
SUPPORTED_IMAGE_MIMES: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
MAX_IMAGE_DIMENSION = 2400
_MIN_READABLE_CHARS = 10
_ALNUM_OR_INDIC_RE = re.compile(r"[A-Za-z0-9\u0B80-\u0BFF\u0900-\u097F]")


class ImageValidationError(ValueError):
    """Raised when uploaded image bytes are empty, corrupted, or unsupported."""

    def __init__(self, message: str, error_type: str = "invalid_image", status_code: int = 400):
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code


class OCRUnavailableError(RuntimeError):
    """Raised when no working OCR backend (Tesseract or Vision AI provider) is available."""

    def __init__(self, message: str, error_type: str = "ocr_unavailable", status_code: int = 400):
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code


def is_local_tesseract_available() -> tuple[bool, str]:
    """Check whether pytesseract and the native Tesseract binary are usable."""
    try:
        import pytesseract  # type: ignore
    except ImportError:
        return False, "pytesseract package is not installed."

    cmd = pytesseract.pytesseract.tesseract_cmd
    if shutil.which(cmd) is None:
        return False, "Tesseract OCR executable is not installed on PATH."

    try:
        version = pytesseract.get_tesseract_version()
        return True, f"Available (Tesseract {version})"
    except Exception as exc:
        return False, f"Tesseract executable check failed: {exc}"


def _detect_tesseract_languages() -> str:
    """Use eng+tam when Tamil traineddata is present, otherwise eng."""
    try:
        import pytesseract  # type: ignore

        langs = set(pytesseract.get_languages(config="") or [])
        preferred = [lang for lang in ("eng", "tam") if lang in langs]
        if preferred:
            return "+".join(preferred)
    except Exception:
        pass
    return "eng"


def validate_and_prepare_image(
    image_bytes: bytes,
    filename: str = "",
    max_dimension: int = MAX_IMAGE_DIMENSION,
) -> tuple[bytes, str, dict[str, int]]:
    """Validate JPG/JPEG/PNG bytes, apply EXIF orientation, and safely downscale huge scans."""
    if not image_bytes:
        raise ImageValidationError("Uploaded image file is empty.", error_type="empty_image")

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img_format = (img.format or "").upper()
            if img_format not in {"JPEG", "JPG", "PNG"}:
                raise ImageValidationError(
                    f"Unsupported image format '{img_format or 'unknown'}'. Please upload JPG, JPEG, or PNG.",
                    error_type="unsupported_image_format",
                )

            oriented = ImageOps.exif_transpose(img)
            width, height = oriented.size
            if width <= 0 or height <= 0:
                raise ImageValidationError("Image has invalid dimensions.", error_type="corrupted_image")

            if max(width, height) > max_dimension:
                scale = max_dimension / float(max(width, height))
                new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
                oriented = oriented.resize(new_size, Image.Resampling.LANCZOS)
                width, height = oriented.size

            out = io.BytesIO()
            if img_format == "PNG":
                if oriented.mode not in {"RGB", "L", "RGBA"}:
                    oriented = oriented.convert("RGB")
                oriented.save(out, format="PNG", optimize=True)
                mime_type = "image/png"
            else:
                if oriented.mode != "RGB":
                    oriented = oriented.convert("RGB")
                oriented.save(out, format="JPEG", quality=92, optimize=True)
                mime_type = "image/jpeg"

            return out.getvalue(), mime_type, {"width": width, "height": height}
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        label = f" '{filename}'" if filename else ""
        raise ImageValidationError(
            f"Unable to read image{label}. The file may be corrupted or not a valid JPG/JPEG/PNG image.",
            error_type="corrupted_image",
        ) from exc


def _count_readable_chars(text: str) -> int:
    return len(_ALNUM_OR_INDIC_RE.findall(text or ""))


def _run_tesseract_ocr(image_bytes: bytes) -> str:
    import pytesseract  # type: ignore

    lang = _detect_tesseract_languages()
    with Image.open(io.BytesIO(image_bytes)) as img:
        return pytesseract.image_to_string(img, lang=lang) or ""


def extract_text_from_image(
    image_bytes: bytes,
    mime_type: str = "image/png",
    provider: Any | None = None,
    page_label: str = "",
    preferred_engine: str = "auto",
) -> dict[str, Any]:
    """Extract text from image bytes using the best available real OCR engine.

    Returns:
        {
            "text": str,
            "engine": str,           # "tesseract" | "<provider.name>_vision"
            "model": str | None,
            "readable": bool,
            "char_count": int,
            "warning": str | None,
        }
    """
    if not image_bytes:
        return {
            "text": "",
            "engine": "none",
            "model": None,
            "readable": False,
            "char_count": 0,
            "warning": "Image content is empty.",
        }

    tesseract_ok, tesseract_status = is_local_tesseract_available()
    provider_supports_ocr = provider is not None and callable(getattr(provider, "extract_text_from_image", None))

    # Check if the provider is configured when it exists
    provider_configured = False
    if provider_supports_ocr:
        try:
            provider_configured, _ = provider.is_configured()
        except Exception:
            provider_configured = False

    errors: list[str] = []

    def _try_tesseract() -> dict[str, Any] | None:
        if not tesseract_ok:
            return None
        try:
            text = _run_tesseract_ocr(image_bytes).strip()
            readable = _count_readable_chars(text) >= _MIN_READABLE_CHARS
            return {
                "text": text,
                "engine": "tesseract",
                "model": None,
                "readable": readable,
                "char_count": len(text),
                "warning": None if readable else "OCR extracted very little readable text from this image/page.",
            }
        except Exception as exc:
            errors.append(f"Tesseract OCR failed: {exc}")
            logger.warning("Tesseract OCR failed (%s): %s", page_label or "image", exc)
            return None

    def _try_provider_vision() -> dict[str, Any] | None:
        if not provider_supports_ocr or not provider_configured:
            return None
        try:
            text, model_used = provider.extract_text_from_image(
                image_bytes=image_bytes,
                mime_type=mime_type,
                page_label=page_label,
            )
            cleaned = (text or "").strip()
            readable = _count_readable_chars(cleaned) >= _MIN_READABLE_CHARS
            return {
                "text": cleaned,
                "engine": f"{getattr(provider, 'name', 'ai')}_vision",
                "model": model_used,
                "readable": readable,
                "char_count": len(cleaned),
                "warning": None if readable else "OCR extracted very little readable text from this image/page.",
            }
        except (AIProviderNotConfiguredError, AIProviderError) as exc:
            errors.append(f"AI Vision OCR failed: {exc}")
            logger.warning("AI Vision OCR failed (%s): %s", page_label or "image", exc)
            return None
        except Exception as exc:
            errors.append(f"Unexpected AI Vision OCR error: {exc}")
            logger.warning("Unexpected AI Vision OCR error (%s): %s", page_label or "image", exc)
            return None

    # Prefer AI vision for multilingual deeds (English + Tamil + scans) when configured,
    # and fall back to Tesseract — or honor explicit preferred_engine="tesseract".
    order = (_try_tesseract, _try_provider_vision) if preferred_engine == "tesseract" else (_try_provider_vision, _try_tesseract)

    for attempt in order:
        result = attempt()
        if result is not None:
            return result

    detail = "; ".join(errors) if errors else f"Local Tesseract: {tesseract_status}."
    raise OCRUnavailableError(
        "No working OCR engine is available for scanned pages or images. "
        "Configure a vision-capable AI provider (e.g., GEMINI_API_KEY in backend/.env) "
        f"or install Tesseract OCR locally. Details: {detail}",
        error_type="ocr_unavailable",
        status_code=400,
    )
