"""Custom HTTP AI API adapter for connecting an existing backend/model endpoint."""

from __future__ import annotations

from typing import Any

import requests

from ai_service.base import (
    DEED_JSON_SCHEMA,
    AIProvider,
    AIProviderError,
    AIProviderNotConfiguredError,
)
from config import Config


def _resolve_dot_path(payload: Any, path: str) -> Any:
    if not path:
        return payload
    current = payload
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit():
            idx = int(part)
            if 0 <= idx < len(current):
                current = current[idx]
            else:
                raise AIProviderError(
                    f"AI_API_RESPONSE_PATH '{path}' index {idx} is out of range.",
                    status_code=502,
                    provider="custom_api",
                )
        else:
            raise AIProviderError(
                f"AI_API_RESPONSE_PATH '{path}' not found in API response.",
                status_code=502,
                provider="custom_api",
            )
    return current


class CustomAPIProvider(AIProvider):
    name = "custom_api"
    display_name = "Custom HTTP AI API"
    required_env = ["AI_API_URL", "AI_API_KEY"]

    def __init__(self, cfg: Config):
        self.url = cfg.ai_api_url
        self.api_key = cfg.ai_api_key
        self.auth_header = cfg.ai_api_auth_header or "Authorization"
        self.auth_prefix = cfg.ai_api_auth_prefix
        self.response_path = cfg.ai_api_response_path
        self.timeout = cfg.ai_request_timeout

    def is_configured(self) -> tuple[bool, str]:
        if not self.url:
            return False, "Missing AI_API_URL in backend/.env."
        return True, f"Ready (endpoint: {self.url})"

    def generate_with_prompt(self, system_instruction: str, user_prompt: str) -> tuple[Any, str | None]:
        configured, message = self.is_configured()
        if not configured:
            raise AIProviderNotConfiguredError(
                f"{message} Set AI_API_URL (and AI_API_KEY if required) in backend/.env and restart FastAPI.",
                provider=self.name,
                required_env=self.required_env,
            )

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            prefix = f"{self.auth_prefix} " if self.auth_prefix else ""
            headers[self.auth_header] = f"{prefix}{self.api_key}"

        payload = {
            "system_instruction": system_instruction,
            "prompt": user_prompt,
            "schema": DEED_JSON_SCHEMA,
        }

        try:
            response = requests.post(self.url, json=payload, headers=headers, timeout=self.timeout)
        except requests.Timeout as exc:
            raise AIProviderError(
                f"Custom AI API timed out after {self.timeout}s.",
                status_code=504,
                provider=self.name,
                error_type="timeout",
            ) from exc
        except requests.RequestException as exc:
            raise AIProviderError(
                f"Unable to reach custom AI API ({self.url}): {exc}",
                status_code=502,
                provider=self.name,
                error_type="connection_error",
            ) from exc

        if not response.ok:
            raise AIProviderError(
                f"Custom AI API returned HTTP {response.status_code}: {response.text[:400]}",
                status_code=502,
                provider=self.name,
                error_type="api_error",
            )

        try:
            body = response.json()
        except ValueError:
            return response.text, self.url

        return _resolve_dot_path(body, self.response_path), self.url
