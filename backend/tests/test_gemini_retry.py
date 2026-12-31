"""Tests for Gemini retry, exponential backoff, fallback model, and error handling."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from ai_service.base import AIProviderError
from ai_service.gemini_provider import GeminiProvider
from config import Config


def _ok_resp(text: str = '{"document_type": "Sale Deed"}') -> MagicMock:
    r = MagicMock()
    r.ok = True
    r.status_code = 200
    r.headers = {}
    r.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    return r


def _err_resp(status_code: int, message: str, api_status: str = "", headers: dict | None = None) -> MagicMock:
    r = MagicMock()
    r.ok = False
    r.status_code = status_code
    r.headers = headers or {}
    payload = {"error": {"code": status_code, "status": api_status, "message": message}}
    r.json.return_value = payload
    r.text = json.dumps(payload)
    return r


def _make_cfg(**overrides) -> Config:
    base = dict(
        gemini_api_key="test-secret-key-never-expose",
        gemini_model="gemini-3.5-flash-lite",
        gemini_fallback_models=["gemini-3.1-flash-lite"],
        gemini_max_retries=3,
        gemini_retry_backoff_seconds=1.0,
    )
    base.update(overrides)
    return Config(**base)


def test_retries_503_with_exponential_backoff_and_succeeds():
    provider = GeminiProvider(_make_cfg())
    responses = [
        _err_resp(503, "This model is currently experiencing high demand.", "UNAVAILABLE"),
        _err_resp(503, "This model is currently experiencing high demand.", "UNAVAILABLE"),
        _ok_resp('{"status": "ok"}'),
    ]

    sleep_delays: list[float] = []
    with (
        patch("ai_service.gemini_provider.requests.post", side_effect=responses) as mock_post,
        patch("ai_service.gemini_provider.time.sleep", side_effect=lambda s: sleep_delays.append(s)),
    ):
        text, model_used = provider.generate_with_prompt("sys", "user")

    assert text == '{"status": "ok"}'
    assert model_used == "gemini-3.5-flash-lite"
    assert mock_post.call_count == 3
    assert len(sleep_delays) == 2
    # Exponential backoff: ~1.0s then ~2.0s (plus small jitter)
    assert 1.0 <= sleep_delays[0] <= 1.5
    assert 2.0 <= sleep_delays[1] <= 2.5


def test_retries_429_and_honors_retry_after_header():
    provider = GeminiProvider(_make_cfg())
    responses = [
        _err_resp(429, "Quota exceeded.", "RESOURCE_EXHAUSTED", headers={"Retry-After": "4"}),
        _ok_resp('{"status": "recovered"}'),
    ]
    sleep_delays: list[float] = []
    with (
        patch("ai_service.gemini_provider.requests.post", side_effect=responses),
        patch("ai_service.gemini_provider.time.sleep", side_effect=lambda s: sleep_delays.append(s)),
    ):
        text, model_used = provider.generate_with_prompt("sys", "user")

    assert text == '{"status": "recovered"}'
    assert model_used == "gemini-3.5-flash-lite"
    assert sleep_delays == [4.0]


def test_falls_back_to_configured_model_after_primary_exhausts_503():
    provider = GeminiProvider(_make_cfg())
    # Primary fails 4 times (initial + 3 retries), fallback succeeds immediately
    responses = [
        _err_resp(503, "High demand", "UNAVAILABLE"),
        _err_resp(503, "High demand", "UNAVAILABLE"),
        _err_resp(503, "High demand", "UNAVAILABLE"),
        _err_resp(503, "High demand", "UNAVAILABLE"),
        _ok_resp('{"from": "fallback"}'),
    ]
    with (
        patch("ai_service.gemini_provider.requests.post", side_effect=responses) as mock_post,
        patch("ai_service.gemini_provider.time.sleep"),
    ):
        text, model_used = provider.generate_with_prompt("sys", "user")

    assert text == '{"from": "fallback"}'
    assert model_used == "gemini-3.1-flash-lite"
    assert mock_post.call_count == 5
    assert "/models/gemini-3.5-flash-lite:" in mock_post.call_args_list[0].args[0]
    assert "/models/gemini-3.1-flash-lite:" in mock_post.call_args_list[4].args[0]


def test_all_retries_and_fallback_fail_returns_friendly_503_without_key_leak():
    provider = GeminiProvider(_make_cfg(gemini_max_retries=3))
    always_503 = [_err_resp(503, "This model is currently experiencing high demand.", "UNAVAILABLE")] * 8

    with (
        patch("ai_service.gemini_provider.requests.post", side_effect=always_503) as mock_post,
        patch("ai_service.gemini_provider.time.sleep"),
    ):
        with pytest.raises(AIProviderError) as exc_info:
            provider.generate_with_prompt("sys", "user")

    err = exc_info.value
    assert err.status_code == 503
    assert err.error_type == "service_unavailable"
    assert "high demand" in str(err).lower()
    assert "gemini-3.5-flash-lite" in str(err)
    assert "gemini-3.1-flash-lite" in str(err)
    assert "test-secret-key-never-expose" not in str(err)
    # 2 models * (1 initial + 3 retries) = 8 calls
    assert mock_post.call_count == 8


def test_invalid_api_key_fails_immediately_without_retry_or_fallback():
    provider = GeminiProvider(_make_cfg())
    with (
        patch(
            "ai_service.gemini_provider.requests.post",
            return_value=_err_resp(400, "API key not valid.", "INVALID_ARGUMENT"),
        ) as mock_post,
        patch("ai_service.gemini_provider.time.sleep") as mock_sleep,
    ):
        with pytest.raises(AIProviderError) as exc_info:
            provider.generate_with_prompt("sys", "user")

    assert exc_info.value.error_type == "invalid_api_key"
    assert mock_post.call_count == 1
    assert mock_sleep.call_count == 0
    assert "test-secret-key-never-expose" not in str(exc_info.value)


def test_404_primary_model_skips_retries_and_uses_fallback():
    provider = GeminiProvider(_make_cfg())
    responses = [
        _err_resp(404, "This model is no longer available.", "NOT_FOUND"),
        _ok_resp('{"ok": true}'),
    ]
    with (
        patch("ai_service.gemini_provider.requests.post", side_effect=responses) as mock_post,
        patch("ai_service.gemini_provider.time.sleep") as mock_sleep,
    ):
        text, model_used = provider.generate_with_prompt("sys", "user")

    assert text == '{"ok": true}'
    assert model_used == "gemini-3.1-flash-lite"
    assert mock_post.call_count == 2
    assert mock_sleep.call_count == 0


def test_vision_ocr_also_retries_and_falls_back():
    provider = GeminiProvider(_make_cfg(gemini_max_retries=1))
    responses = [
        _err_resp(500, "Internal error", "INTERNAL"),
        _err_resp(503, "High demand", "UNAVAILABLE"),
        _ok_resp("Extracted OCR text from page 1"),
    ]
    with (
        patch("ai_service.gemini_provider.requests.post", side_effect=responses),
        patch("ai_service.gemini_provider.time.sleep"),
    ):
        text, model_used = provider.extract_text_from_image(b"fake-png", "image/png", "Page 1")

    assert text == "Extracted OCR text from page 1"
    assert model_used == "gemini-3.1-flash-lite"
