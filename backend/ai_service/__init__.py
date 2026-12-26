"""Real AI provider registry & factory (no mocks or hardcoded JSON fallbacks)."""

from __future__ import annotations

from typing import Any

from ai_service.base import AIProvider, AIProviderError
from ai_service.custom_api_provider import CustomAPIProvider
from ai_service.gemini_provider import GeminiProvider
from ai_service.openai_compatible import OpenAICompatibleProvider
from config import Config, config as default_config


def build_providers(cfg: Config | None = None) -> dict[str, AIProvider]:
    active_cfg = cfg or default_config
    providers: list[AIProvider] = [
        GeminiProvider(active_cfg),
        OpenAICompatibleProvider(active_cfg),
        CustomAPIProvider(active_cfg),
    ]
    return {p.name: p for p in providers}


def get_provider(provider_name: str | None = None, cfg: Config | None = None) -> AIProvider:
    active_cfg = cfg or default_config
    registry = build_providers(active_cfg)
    selected = (provider_name or active_cfg.ai_provider or "gemini").strip().lower()
    if selected not in registry:
        supported = ", ".join(registry.keys())
        raise AIProviderError(
            f"Unknown AI provider '{selected}'. Supported providers: {supported}.",
            status_code=400,
            provider=selected,
            error_type="invalid_provider",
        )
    return registry[selected]


def list_providers(cfg: Config | None = None) -> list[dict[str, Any]]:
    active_cfg = cfg or default_config
    return [provider.metadata() for provider in build_providers(active_cfg).values()]
