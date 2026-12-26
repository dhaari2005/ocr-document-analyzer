"""Environment-based configuration for Stage 1 (noise removal) and Stage 2 (real AI JSON generation)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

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


def _parse_origins(value: str | None) -> list[str]:
    if not value or not value.strip():
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    return [origin.strip() for origin in value.split(",") if origin.strip()]


@dataclass
class Config:
    flask_host: str = field(default_factory=lambda: os.getenv("FLASK_HOST", "127.0.0.1"))
    flask_port: int = field(default_factory=lambda: _parse_int(os.getenv("FLASK_PORT"), 5000))
    flask_debug: bool = field(default_factory=lambda: _parse_bool(os.getenv("FLASK_DEBUG"), True))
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
        default_factory=lambda: os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
        .strip()
        .rstrip("/")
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


config = Config()
