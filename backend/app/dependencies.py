"""Shared API dependencies; keep provider selection out of route handlers."""

from fastapi import HTTPException

from app.analysis.gemini_provider import GeminiProvider, LiveGeminiProvider, MockGeminiProvider
from app.config import get_settings


def get_analysis_provider() -> GeminiProvider:
    settings = get_settings()
    if settings.analysis_provider == "mock":
        return MockGeminiProvider()
    if not settings.gemini_api_key:
        raise HTTPException(status_code=503, detail="Gemini provider is not configured")
    return LiveGeminiProvider(settings.gemini_api_key, settings.gemini_model)
