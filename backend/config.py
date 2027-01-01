"""Environment-based configuration for Stage 1 (noise removal) and Stage 2 (real AI JSON generation)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_FALLBACK_MODELS = ("gemini-3.1-flash-lite",)
DEFAULT_GEMINI_MAX_RETRIES = 3
DEFAULT_GEMINI_RETRY_BACKOFF_SECONDS = 1.0

# Explicitly load backend/.env before Config is initialized, regardless of CWD
_ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=_ENV_PATH, override=True)


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def _parse_float(value: str | None, default: float) -> float:
    if value is None or not value.strip():
        return default
    try:
        return float(value.strip())
    except ValueError:
        return default


def _parse_csv(value: str | None, default: list[str] | tuple[str, ...] = ()) -> list[str]:
    if value is None or not value.strip():
        return list(default)
    return [item.strip() for item in value.split(",") if item.strip()]


def _parse_origins(value: str | None) -> list[str]:
    if not value or not value.strip():
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    return [origin.strip() for origin in value.split(",") if origin.strip()]


@dataclass
class Config:
    api_host: str = field(default_factory=lambda: os.getenv("API_HOST") or os.getenv("FLASK_HOST", "127.0.0.1"))
    api_port: int = field(
        default_factory=lambda: _parse_int(os.getenv("API_PORT") or os.getenv("FLASK_PORT"), 5000)
    )
    api_reload: bool = field(
        default_factory=lambda: _parse_bool(
            os.getenv("API_RELOAD") if os.getenv("API_RELOAD") is not None else os.getenv("FLASK_DEBUG"),
            True,
        )
    )
    cors_origins: list[str] = field(default_factory=lambda: _parse_origins(os.getenv("CORS_ORIGINS")))
    max_input_chars: int = field(default_factory=lambda: _parse_int(os.getenv("MAX_INPUT_CHARS"), 500_000))

    # Stage 2: Real AI provider settings (no mock / hardcoded provider)
    ai_provider: str = field(default_factory=lambda: os.getenv("AI_PROVIDER", "gemini").strip().lower())
    ai_request_timeout: int = field(default_factory=lambda: _parse_int(os.getenv("AI_REQUEST_TIMEOUT"), 60))

    # Google Gemini API
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(
        default_factory=lambda: (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    )
    gemini_base_url: str = field(
        default_factory=lambda: (
            os.getenv("GEMINI_API_URL")
            or os.getenv("GEMINI_BASE_URL")
            or "https://generativelanguage.googleapis.com/v1beta"
        )
        .strip()
        .rstrip("/")
    )
    gemini_auth_header: str = field(
        default_factory=lambda: (os.getenv("GEMINI_AUTH_HEADER") or "x-goog-api-key").strip()
    )
    gemini_auth_prefix: str = field(
        default_factory=lambda: os.getenv("GEMINI_AUTH_PREFIX", "").strip()
    )
    gemini_fallback_models: list[str] = field(
        default_factory=lambda: _parse_csv(
            os.getenv("GEMINI_FALLBACK_MODELS") or os.getenv("GEMINI_FALLBACK_MODEL"),
            DEFAULT_GEMINI_FALLBACK_MODELS,
        )
    )
    gemini_max_retries: int = field(
        default_factory=lambda: max(0, min(3, _parse_int(os.getenv("GEMINI_MAX_RETRIES"), DEFAULT_GEMINI_MAX_RETRIES)))
    )
    gemini_retry_backoff_seconds: float = field(
        default_factory=lambda: max(
            0.0, _parse_float(os.getenv("GEMINI_RETRY_BACKOFF_SECONDS"), DEFAULT_GEMINI_RETRY_BACKOFF_SECONDS)
        )
    )

    # OpenAI-compatible API
    openai_base_url: str = field(
        default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    )
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip())
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip())

    # Custom HTTP AI API
    ai_api_url: str = field(default_factory=lambda: os.getenv("AI_API_URL", "").strip())
    ai_api_key: str = field(default_factory=lambda: os.getenv("AI_API_KEY", "").strip())
    ai_api_auth_header: str = field(default_factory=lambda: os.getenv("AI_API_AUTH_HEADER", "Authorization").strip())
    ai_api_auth_prefix: str = field(default_factory=lambda: os.getenv("AI_API_AUTH_PREFIX", "Bearer").strip())
    ai_api_response_path: str = field(default_factory=lambda: os.getenv("AI_API_RESPONSE_PATH", "").strip())

    # Additive: Multi-document PDF & Image upload settings
    max_upload_mb: int = field(default_factory=lambda: _parse_int(os.getenv("MAX_UPLOAD_MB"), 50))
    pdf_ocr_dpi: int = field(default_factory=lambda: _parse_int(os.getenv("PDF_OCR_DPI"), 180))
    pdf_max_pages: int = field(default_factory=lambda: _parse_int(os.getenv("PDF_MAX_PAGES"), 200))
    multi_doc_max_workers: int = field(default_factory=lambda: _parse_int(os.getenv("MULTI_DOC_MAX_WORKERS"), 1))
    doc_library_dir: str = field(
        default_factory=lambda: os.getenv(
            "DOC_LIBRARY_DIR",
            str(Path(__file__).resolve().parent / "data" / "doc_library"),
        ).strip()
    )

    # Case document pipeline settings (no-AI cleaning + block summary + AI JSON)
    summary_target_ratio: float = field(
        default_factory=lambda: min(1.0, max(0.1, _parse_float(os.getenv("SUMMARY_TARGET_RATIO"), 0.55)))
    )
    summary_max_chars: int = field(
        default_factory=lambda: max(200, _parse_int(os.getenv("SUMMARY_MAX_CHARS"), 18000))
    )
    max_case_files: int = field(
        default_factory=lambda: max(1, _parse_int(os.getenv("MAX_CASE_FILES"), 50))
    )
    max_case_total_chars: int = field(
        default_factory=lambda: max(1, _parse_int(os.getenv("MAX_CASE_TOTAL_CHARS"), 5_000_000))
    )
    case_db_path: str = field(
        default_factory=lambda: os.getenv(
            "CASE_DB_PATH",
            str(Path(__file__).resolve().parent / "data" / "cases.db"),
        ).strip()
    )


config = Config()
