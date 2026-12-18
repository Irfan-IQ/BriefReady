"""Shared API dependencies; keep provider selection out of route handlers."""

from fastapi import HTTPException

from functools import lru_cache

from app.analysis.gemini_manager import GeminiKeyManager
from app.analysis.gemini_provider import GeminiProvider, LiveGeminiProvider, MockGeminiProvider
from app.auth import current_user_optional, current_user_required
from app.config import get_settings

__all__ = [
    "current_user_optional",
    "current_user_required",
    "get_analysis_provider",
]


def get_analysis_provider() -> GeminiProvider:
    settings = get_settings()
    if settings.analysis_provider == "mock" or settings.gemini_mock_mode:
        return MockGeminiProvider()
    keys = settings.gemini_api_keys()
    if not keys:
        raise HTTPException(status_code=503, detail="Gemini provider is not configured")
    return LiveGeminiProvider(get_gemini_manager(tuple(keys)), settings.gemini_model)


@lru_cache
def get_gemini_manager(keys: tuple[tuple[str, str], ...]) -> GeminiKeyManager:
    settings = get_settings()
    # Leave time for the pipeline to receive and classify provider failures.
    # Otherwise its outer extraction timeout masks the upstream error.
    extraction_window = min(settings.analysis_extraction_budget_seconds,
                            settings.analysis_deadline_seconds - settings.analysis_finalization_reserve_seconds)
    provider_window = max(1.0, extraction_window - 1.0)
    return GeminiKeyManager(
        list(keys),
        max_retries=settings.gemini_max_retries,
        request_timeout_seconds=min(settings.gemini_request_timeout_seconds, provider_window),
        total_timeout_seconds=min(settings.gemini_total_timeout_seconds, provider_window),
        rate_limit_cooldown_seconds=settings.gemini_rate_limit_cooldown_seconds,
    )
