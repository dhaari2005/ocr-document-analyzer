"""OpenAI-compatible Chat Completions API provider (OpenAI, Groq, OpenRouter, Ollama, vLLM, etc.)."""

from __future__ import annotations

import base64
from typing import Any

import requests

from ai_service.base import (
    AIProvider,
    AIProviderError,
    AIProviderNotConfiguredError,
)
from config import Config


class OpenAICompatibleProvider(AIProvider):
    name = "openai_compatible"
    display_name = "OpenAI-Compatible API"
    required_env = ["OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL"]

    def __init__(self, cfg: Config):
        self.base_url = cfg.openai_base_url
        self.api_key = cfg.openai_api_key
        self.model = cfg.openai_model or "gpt-4o-mini"
        self.timeout = cfg.ai_request_timeout

    def is_configured(self) -> tuple[bool, str]:
        if not self.base_url:
            return False, "Missing OPENAI_BASE_URL in backend/.env."
        is_local = any(host in self.base_url for host in ("localhost", "127.0.0.1"))
        if not self.api_key and not is_local:
            return False, "Missing OPENAI_API_KEY in backend/.env."
        return True, f"Ready (model: {self.model})"

    def generate_with_prompt(self, system_instruction: str, user_prompt: str) -> tuple[Any, str | None]:
        configured, message = self.is_configured()
        if not configured:
            raise AIProviderNotConfiguredError(
                f"{message} Add your API credentials to backend/.env (or point OPENAI_BASE_URL to a local server like Ollama) and restart FastAPI.",
                provider=self.name,
                required_env=self.required_env,
            )

        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
        }

        try:
            response = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
        except requests.Timeout as exc:
            raise AIProviderError(
                f"OpenAI-compatible API timed out after {self.timeout}s.",
                status_code=504,
                provider=self.name,
                error_type="timeout",
            ) from exc
        except requests.RequestException as exc:
            raise AIProviderError(
                f"Unable to reach OpenAI-compatible API ({url}): {exc}",
                status_code=502,
                provider=self.name,
                error_type="connection_error",
            ) from exc

        if not response.ok:
            raise AIProviderError(
                f"OpenAI-compatible API returned HTTP {response.status_code}: {response.text[:400]}",
                status_code=502,
                provider=self.name,
                error_type="api_error",
            )

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            model_used = body.get("model") or self.model
            return content, model_used
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                f"Unexpected response structure from OpenAI-compatible API: {exc}",
                status_code=502,
                provider=self.name,
                error_type="api_error",
            ) from exc

    def extract_text_from_image(
        self,
        image_bytes: bytes,
        mime_type: str = "image/png",
        page_label: str = "",
    ) -> tuple[str, str | None]:
        """Extract verbatim OCR text using an OpenAI-compatible vision model (e.g., Qwen-VL, GPT-4o)."""
        configured, message = self.is_configured()
        if not configured:
            raise AIProviderNotConfiguredError(
                f"{message} Add your API credentials to backend/.env (or point OPENAI_BASE_URL to a local server like Ollama) and restart FastAPI.",
                provider=self.name,
                required_env=self.required_env,
            )

        b64_data = base64.b64encode(image_bytes).decode("ascii")
        data_url = f"data:{mime_type or 'image/png'};base64,{b64_data}"
        label_prefix = f" ({page_label})" if page_label else ""
        prompt = (
            f"Perform exact verbatim OCR on this document image{label_prefix}. "
            "Extract ALL visible text in original reading order, including headings, "
            "Tamil/English/Hindi text, tables, document/registration numbers, dates, names, "
            "amounts, survey numbers, boundaries, stamps, seals, and handwritten notes if legible. "
            "Do NOT summarize, do NOT translate, do NOT invent unreadable text. Return plain text only."
        )

        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
        }

        try:
            response = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
        except requests.Timeout as exc:
            raise AIProviderError(
                f"OpenAI-compatible Vision OCR timed out after {self.timeout}s.",
                status_code=504,
                provider=self.name,
                error_type="timeout",
            ) from exc
        except requests.RequestException as exc:
            raise AIProviderError(
                f"Unable to reach OpenAI-compatible API ({url}) for OCR: {exc}",
                status_code=502,
                provider=self.name,
                error_type="connection_error",
            ) from exc

        if not response.ok:
            raise AIProviderError(
                f"OpenAI-compatible Vision OCR returned HTTP {response.status_code}: {response.text[:400]}",
                status_code=502,
                provider=self.name,
                error_type="api_error",
            )

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            model_used = body.get("model") or self.model
            return (content or "").strip(), model_used
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                f"Unexpected OCR response structure from OpenAI-compatible API: {exc}",
                status_code=502,
                provider=self.name,
                error_type="api_error",
            ) from exc
