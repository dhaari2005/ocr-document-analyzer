"""Google Gemini REST API provider for Stage 2 JSON generation."""

from __future__ import annotations

from typing import Any

import requests

from ai_service.base import (
    AIProvider,
    AIProviderError,
    AIProviderNotConfiguredError,
)
from config import DEFAULT_GEMINI_MODEL, Config


class GeminiProvider(AIProvider):
    name = "gemini"
    display_name = "Google Gemini API"
    required_env = ["GEMINI_API_KEY", "GEMINI_MODEL"]

    def __init__(self, cfg: Config):
        self.api_key = cfg.gemini_api_key
        raw_model = (cfg.gemini_model or DEFAULT_GEMINI_MODEL).strip()
        if raw_model.startswith("models/"):
            raw_model = raw_model[len("models/") :]
        self.model = raw_model or DEFAULT_GEMINI_MODEL
        self.base_url = cfg.gemini_base_url
        self.timeout = cfg.ai_request_timeout

    def is_configured(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "Missing GEMINI_API_KEY in backend/.env."
        return True, f"Ready (model: {self.model})"

    def generate_with_prompt(self, system_instruction: str, user_prompt: str) -> tuple[Any, str | None]:
        configured, message = self.is_configured()
        if not configured:
            raise AIProviderNotConfiguredError(
                f"{message} Add your Gemini API key to backend/.env and restart the Flask server.",
                provider=self.name,
                required_env=self.required_env,
            )

        url = f"{self.base_url}/models/{self.model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        payload = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_prompt}],
                }
            ],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
            },
        }

        try:
            response = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
        except requests.Timeout as exc:
            raise AIProviderError(
                f"Gemini API request timed out after {self.timeout}s.",
                status_code=504,
                provider=self.name,
                error_type="timeout",
            ) from exc
        except requests.RequestException as exc:
            raise AIProviderError(
                f"Unable to reach Gemini API: {exc}",
                status_code=502,
                provider=self.name,
                error_type="connection_error",
            ) from exc

        if not response.ok:
            raise AIProviderError(
                f"Gemini API returned HTTP {response.status_code}: {response.text[:400]}",
                status_code=502,
                provider=self.name,
                error_type="api_error",
            )

        try:
            body = response.json()
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            return text, self.model
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                f"Unexpected response structure from Gemini API: {exc}",
                status_code=502,
                provider=self.name,
                error_type="api_error",
            ) from exc
