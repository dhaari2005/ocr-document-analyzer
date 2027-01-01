"""Google Gemini REST API provider for Stage 2 JSON generation and OCR.

Includes automatic exponential-backoff retries for transient HTTP errors
(503, 429, 500, 502, 504) and temporary network/timeout failures, plus optional
configurable fallback Gemini model(s) when the primary model is unavailable.
Never logs or exposes API keys.
"""

from __future__ import annotations

import base64
import logging
import random
import re
import time
from typing import Any

import requests

from ai_service.base import (
    AIProvider,
    AIProviderError,
    AIProviderNotConfiguredError,
)
from config import (
    DEFAULT_GEMINI_FALLBACK_MODELS,
    DEFAULT_GEMINI_MAX_RETRIES,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GEMINI_RETRY_BACKOFF_SECONDS,
    Config,
)

logger = logging.getLogger("ocr_pipeline.gemini_provider")

RETRYABLE_HTTP_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
MAX_ALLOWED_RETRIES = 3
MAX_RETRY_DELAY_SECONDS = 15.0


def _normalize_model_name(name: str | None) -> str:
    raw = (name or "").strip()
    if raw.startswith("models/"):
        raw = raw[len("models/") :]
    return raw


_FULL_ENDPOINT_RE = re.compile(
    r"^(?P<prefix>.*?/models/)(?P<model>[^/:?#]+)"
    r"(?P<suffix>:(?:generateContent|streamGenerateContent))(?P<query>\?.*)?$"
)


def _looks_like_full_endpoint(url: str) -> bool:
    path = (url or "").split("?", 1)[0]
    return path.endswith(":generateContent") or path.endswith(":streamGenerateContent")


def _parse_retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        delay = float(value.strip())
        if delay >= 0:
            return min(delay, MAX_RETRY_DELAY_SECONDS)
    except ValueError:
        return None
    return None


def _compute_backoff_delay(base_delay: float, attempt: int, retry_after: float | None = None) -> float:
    """Calculate exponential backoff delay (1x, 2x, 4x...) with small jitter, honoring Retry-After."""
    if base_delay <= 0 and retry_after is None:
        return 0.0
    if retry_after is not None:
        return min(retry_after, MAX_RETRY_DELAY_SECONDS)
    exp = base_delay * (2 ** max(0, attempt - 1))
    jitter = random.uniform(0.0, min(0.35, exp * 0.2)) if exp > 0 else 0.0
    return min(exp + jitter, MAX_RETRY_DELAY_SECONDS)


def _extract_gemini_error_parts(response: requests.Response) -> tuple[str, str]:
    api_status = ""
    api_message = ""
    try:
        err_obj = (response.json() or {}).get("error") or {}
        api_status = str(err_obj.get("status") or "").strip().upper()
        api_message = str(err_obj.get("message") or "").strip()
    except ValueError:
        api_message = (response.text or "").strip()[:300]
    return api_status, api_message


def _is_invalid_api_key_error(status_code: int, api_status: str, api_message: str) -> bool:
    lower_msg = api_message.lower()
    return (
        status_code in {401, 403}
        or "api_key_invalid" in lower_msg
        or "api key not valid" in lower_msg
        or "invalid api key" in lower_msg
        or api_status in {"UNAUTHENTICATED", "PERMISSION_DENIED"}
    )


def _is_model_unavailable_error(status_code: int, api_status: str, api_message: str) -> bool:
    lower_msg = api_message.lower()
    return (
        status_code == 404
        or api_status == "NOT_FOUND"
        or ("model" in lower_msg and ("not found" in lower_msg or "no longer available" in lower_msg))
    )


def _build_gemini_http_error(
    response: requests.Response,
    provider_name: str,
    model: str,
    *,
    attempts_made: int = 1,
    tried_models: list[str] | None = None,
) -> AIProviderError:
    """Convert a Gemini HTTP error response into a clear, actionable AIProviderError (never exposing keys)."""
    status_code = response.status_code
    api_status, api_message = _extract_gemini_error_parts(response)
    lower_msg = api_message.lower()
    models_note = ""
    if tried_models and len(tried_models) > 1:
        models_note = f" Tried models: {', '.join(tried_models)}."

    # Invalid / rejected API key (never retry)
    if _is_invalid_api_key_error(status_code, api_status, api_message):
        return AIProviderError(
            f"Gemini API key was rejected (HTTP {status_code}). Verify GEMINI_API_KEY in backend/.env and ensure the key has Gemini API access enabled. {api_message}".strip(),
            status_code=502,
            provider=provider_name,
            error_type="invalid_api_key",
        )

    # Temporary high demand / service unavailable (503)
    if status_code == 503 or api_status == "UNAVAILABLE" or "high demand" in lower_msg:
        retry_note = f" after {attempts_made} attempt(s)" if attempts_made > 1 else ""
        return AIProviderError(
            f"Google Gemini is temporarily experiencing high demand (HTTP 503). "
            f"Please try again in a few moments.{retry_note}.{models_note}".replace("..", "."),
            status_code=503,
            provider=provider_name,
            error_type="service_unavailable",
        )

    # Quota / rate limit (429)
    if status_code == 429 or api_status == "RESOURCE_EXHAUSTED" or "quota" in lower_msg:
        retry_note = f" after {attempts_made} attempt(s)" if attempts_made > 1 else ""
        return AIProviderError(
            f"Google Gemini rate limit or quota was exceeded (HTTP {status_code}){retry_note}. "
            f"Please wait a moment and try again, or check your quota in Google AI Studio.{models_note}".strip(),
            status_code=429,
            provider=provider_name,
            error_type="quota_exceeded",
        )

    # Other temporary server errors (500, 502, 504)
    if status_code in {500, 502, 504}:
        retry_note = f" after {attempts_made} attempt(s)" if attempts_made > 1 else ""
        return AIProviderError(
            f"Google Gemini encountered a temporary server error (HTTP {status_code}){retry_note}. "
            f"Please try again shortly.{models_note}".strip(),
            status_code=503 if status_code != 504 else 504,
            provider=provider_name,
            error_type="service_unavailable",
        )

    # Model not found / deprecated / unavailable (404)
    if _is_model_unavailable_error(status_code, api_status, api_message):
        return AIProviderError(
            f"Gemini model '{model}' is not available (HTTP {status_code}). "
            f"Update GEMINI_MODEL in backend/.env (e.g., {DEFAULT_GEMINI_MODEL}) and restart FastAPI.{models_note} {api_message}".strip(),
            status_code=502,
            provider=provider_name,
            error_type="model_not_found",
        )

    return AIProviderError(
        f"Gemini API returned HTTP {status_code}: {api_message[:400] or 'Unknown error'}",
        status_code=502,
        provider=provider_name,
        error_type="api_error",
    )


class GeminiProvider(AIProvider):
    name = "gemini"
    display_name = "Google Gemini API"
    required_env = ["GEMINI_API_KEY", "GEMINI_MODEL"]

    def __init__(self, cfg: Config):
        self.api_key = cfg.gemini_api_key
        self.base_url = cfg.gemini_base_url
        self.timeout = cfg.ai_request_timeout
        self.auth_header = str(
            getattr(cfg, "gemini_auth_header", "x-goog-api-key") or "x-goog-api-key"
        ).strip()
        self.auth_prefix = str(getattr(cfg, "gemini_auth_prefix", "") or "").strip()

        self._endpoint_prefix: str | None = None
        self._endpoint_suffix: str | None = None
        self._embedded_model: str | None = None
        self._is_static_endpoint = False
        if "{model}" not in self.base_url:
            full_match = _FULL_ENDPOINT_RE.match(self.base_url)
            if full_match:
                self._endpoint_prefix = full_match.group("prefix")
                self._embedded_model = _normalize_model_name(full_match.group("model"))
                self._endpoint_suffix = full_match.group("suffix") + (full_match.group("query") or "")
            elif _looks_like_full_endpoint(self.base_url):
                self._is_static_endpoint = True

        configured_model = _normalize_model_name(cfg.gemini_model) or DEFAULT_GEMINI_MODEL
        if self._embedded_model and configured_model == DEFAULT_GEMINI_MODEL:
            configured_model = self._embedded_model
        self.model = configured_model

        raw_fallbacks = getattr(cfg, "gemini_fallback_models", DEFAULT_GEMINI_FALLBACK_MODELS) or ()
        deduped_fallbacks: list[str] = []
        for fb in raw_fallbacks:
            norm = _normalize_model_name(fb)
            if norm and norm != self.model and norm not in deduped_fallbacks:
                deduped_fallbacks.append(norm)
        self.fallback_models: list[str] = deduped_fallbacks

        configured_retries = getattr(cfg, "gemini_max_retries", DEFAULT_GEMINI_MAX_RETRIES)
        try:
            self.max_retries = max(0, min(MAX_ALLOWED_RETRIES, int(configured_retries)))
        except (TypeError, ValueError):
            self.max_retries = DEFAULT_GEMINI_MAX_RETRIES

        configured_backoff = getattr(cfg, "gemini_retry_backoff_seconds", DEFAULT_GEMINI_RETRY_BACKOFF_SECONDS)
        try:
            self.retry_backoff_seconds = max(0.0, float(configured_backoff))
        except (TypeError, ValueError):
            self.retry_backoff_seconds = DEFAULT_GEMINI_RETRY_BACKOFF_SECONDS

    def _model_candidates(self) -> list[str]:
        return [self.model, *self.fallback_models]

    def _build_request_url(self, model_name: str) -> str:
        if "{model}" in self.base_url:
            return self.base_url.replace("{model}", model_name)
        if self._endpoint_prefix is not None and self._endpoint_suffix is not None:
            return f"{self._endpoint_prefix}{model_name}{self._endpoint_suffix}"
        if self._is_static_endpoint:
            return self.base_url
        return f"{self.base_url.rstrip('/')}/models/{model_name}:generateContent"

    def _build_headers(self) -> dict[str, str]:
        header_value = f"{self.auth_prefix} {self.api_key}" if self.auth_prefix else self.api_key
        return {
            "Content-Type": "application/json",
            self.auth_header or "x-goog-api-key": header_value,
        }

    def is_configured(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "Missing GEMINI_API_KEY in backend/.env."
        return True, f"Ready (model: {self.model})"

    def _post_with_retry_and_fallback(
        self,
        payload: dict[str, Any],
        *,
        operation_label: str = "Gemini API request",
    ) -> tuple[dict[str, Any], str]:
        """POST to Gemini with exponential-backoff retry (max 3) and configurable fallback models."""
        configured, message = self.is_configured()
        if not configured:
            raise AIProviderNotConfiguredError(
                f"{message} Add your Gemini API key to backend/.env and restart the FastAPI server.",
                provider=self.name,
                required_env=self.required_env,
            )

        headers = self._build_headers()

        candidates = self._model_candidates()
        tried_models: list[str] = []
        total_attempts = 0
        last_error: AIProviderError | None = None

        for model_idx, model_name in enumerate(candidates):
            tried_models.append(model_name)
            has_next_model = model_idx < len(candidates) - 1
            url = self._build_request_url(model_name)

            for retry_idx in range(self.max_retries + 1):
                total_attempts += 1
                try:
                    response = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
                except requests.Timeout as exc:
                    last_error = AIProviderError(
                        f"Google Gemini request timed out after {self.timeout}s. Please try again shortly.",
                        status_code=504,
                        provider=self.name,
                        error_type="timeout",
                    )
                    if retry_idx < self.max_retries:
                        delay = _compute_backoff_delay(self.retry_backoff_seconds, retry_idx + 1)
                        logger.warning(
                            "%s timed out on model '%s' (retry %d/%d); waiting %.2fs.",
                            operation_label,
                            model_name,
                            retry_idx + 1,
                            self.max_retries,
                            delay,
                        )
                        if delay > 0:
                            time.sleep(delay)
                        continue
                    if has_next_model:
                        logger.warning(
                            "%s exhausted retries on model '%s' (timeout); trying fallback model '%s'.",
                            operation_label,
                            model_name,
                            candidates[model_idx + 1],
                        )
                        break
                    raise AIProviderError(
                        f"Google Gemini timed out after {total_attempts} attempt(s)"
                        + (f" across models ({', '.join(tried_models)})" if len(tried_models) > 1 else "")
                        + ". Please try again shortly.",
                        status_code=504,
                        provider=self.name,
                        error_type="timeout",
                    ) from exc
                except requests.RequestException as exc:
                    last_error = AIProviderError(
                        "Unable to reach Google Gemini API due to a temporary network error. Please try again.",
                        status_code=502,
                        provider=self.name,
                        error_type="connection_error",
                    )
                    if retry_idx < self.max_retries:
                        delay = _compute_backoff_delay(self.retry_backoff_seconds, retry_idx + 1)
                        logger.warning(
                            "%s connection error on model '%s' (retry %d/%d); waiting %.2fs.",
                            operation_label,
                            model_name,
                            retry_idx + 1,
                            self.max_retries,
                            delay,
                        )
                        if delay > 0:
                            time.sleep(delay)
                        continue
                    if has_next_model:
                        logger.warning(
                            "%s exhausted retries on model '%s' (connection error); trying fallback model '%s'.",
                            operation_label,
                            model_name,
                            candidates[model_idx + 1],
                        )
                        break
                    raise AIProviderError(
                        "Unable to reach Google Gemini API after multiple attempts. "
                        "Check your internet connection and try again.",
                        status_code=502,
                        provider=self.name,
                        error_type="connection_error",
                    ) from exc

                if response.ok:
                    if model_name != self.model:
                        logger.info(
                            "%s succeeded using fallback model '%s' (primary '%s' was unavailable).",
                            operation_label,
                            model_name,
                            self.model,
                        )
                    elif retry_idx > 0:
                        logger.info(
                            "%s succeeded on model '%s' after %d retry attempt(s).",
                            operation_label,
                            model_name,
                            retry_idx,
                        )
                    try:
                        return response.json(), model_name
                    except ValueError as exc:
                        raise AIProviderError(
                            f"Unexpected non-JSON response from Gemini API: {exc}",
                            status_code=502,
                            provider=self.name,
                            error_type="api_error",
                        ) from exc

                # Non-OK HTTP response
                status_code = response.status_code
                api_status, api_message = _extract_gemini_error_parts(response)

                # Invalid API key: fail immediately (no retry, no fallback)
                if _is_invalid_api_key_error(status_code, api_status, api_message):
                    raise _build_gemini_http_error(response, self.name, model_name)

                # Missing/unavailable model: skip straight to next fallback model if available
                if _is_model_unavailable_error(status_code, api_status, api_message):
                    last_error = _build_gemini_http_error(
                        response,
                        self.name,
                        model_name,
                        attempts_made=total_attempts,
                        tried_models=tried_models,
                    )
                    if has_next_model:
                        logger.warning(
                            "%s model '%s' unavailable (HTTP %d); switching to fallback model '%s'.",
                            operation_label,
                            model_name,
                            status_code,
                            candidates[model_idx + 1],
                        )
                        break
                    raise last_error

                # Retryable temporary errors (503, 429, 500, 502, 504)
                if status_code in RETRYABLE_HTTP_STATUS_CODES:
                    last_error = _build_gemini_http_error(
                        response,
                        self.name,
                        model_name,
                        attempts_made=total_attempts,
                        tried_models=tried_models,
                    )
                    if retry_idx < self.max_retries:
                        retry_after = _parse_retry_after_seconds(response.headers.get("Retry-After"))
                        delay = _compute_backoff_delay(self.retry_backoff_seconds, retry_idx + 1, retry_after)
                        logger.warning(
                            "%s hit HTTP %d on model '%s' (retry %d/%d); backing off %.2fs.",
                            operation_label,
                            status_code,
                            model_name,
                            retry_idx + 1,
                            self.max_retries,
                            delay,
                        )
                        if delay > 0:
                            time.sleep(delay)
                        continue
                    if has_next_model:
                        logger.warning(
                            "%s exhausted %d retries on model '%s' (HTTP %d); switching to fallback model '%s'.",
                            operation_label,
                            self.max_retries,
                            model_name,
                            status_code,
                            candidates[model_idx + 1],
                        )
                        break
                    raise last_error

                # Other non-retryable client error
                raise _build_gemini_http_error(response, self.name, model_name)

        raise last_error or AIProviderError(
            "Google Gemini is temporarily unavailable. Please try again in a few moments.",
            status_code=503,
            provider=self.name,
            error_type="service_unavailable",
        )

    def generate_with_prompt(self, system_instruction: str, user_prompt: str) -> tuple[Any, str | None]:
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

        body, model_used = self._post_with_retry_and_fallback(payload, operation_label="Gemini JSON request")

        try:
            candidates = body.get("candidates") or []
            if not candidates:
                block_reason = (body.get("promptFeedback") or {}).get("blockReason")
                if block_reason:
                    raise AIProviderError(
                        f"Gemini API blocked the request ({block_reason}).",
                        status_code=502,
                        provider=self.name,
                        error_type="content_blocked",
                    )
                raise AIProviderError(
                    "Gemini API returned no candidates in its response.",
                    status_code=502,
                    provider=self.name,
                    error_type="api_error",
                )
            text = candidates[0]["content"]["parts"][0]["text"]
            return text, model_used
        except AIProviderError:
            raise
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                f"Unexpected response structure from Gemini API: {exc}",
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
        """Extract verbatim OCR text from an image using Gemini multimodal API."""
        b64_data = base64.b64encode(image_bytes).decode("ascii")
        label_prefix = f" ({page_label})" if page_label else ""
        prompt = (
            f"Perform exact verbatim OCR on this document image{label_prefix}. "
            "Extract ALL visible text in original reading order, including headings, "
            "Tamil/English/Hindi text, tables, document/registration numbers, dates, names, "
            "amounts, survey numbers, boundaries, stamps, seals, and handwritten notes if legible. "
            "Preserve line breaks and paragraph structure. "
            "Do NOT summarize, do NOT translate, do NOT invent unreadable text, and do NOT wrap output "
            "in markdown code fences. Return plain text only."
        )

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": mime_type or "image/png",
                                "data": b64_data,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {"temperature": 0},
        }

        body, model_used = self._post_with_retry_and_fallback(payload, operation_label="Gemini Vision OCR")

        try:
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            return (text or "").strip(), model_used
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                f"Unexpected OCR response structure from Gemini API: {exc}",
                status_code=502,
                provider=self.name,
                error_type="api_error",
            ) from exc
