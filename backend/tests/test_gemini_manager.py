import asyncio

import pytest

from app.analysis.gemini_manager import GeminiKeyManager, GeminiServiceUnavailable
from app.config import Settings
from app.dependencies import get_gemini_manager


class ProviderError(Exception):
    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


def test_key_discovery_sorts_numbered_keys_and_removes_duplicates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY_10", "ten")
    monkeypatch.setenv("GEMINI_API_KEY_2", "two")
    monkeypatch.setenv("GEMINI_API_KEY_7", "two")
    monkeypatch.setenv("GEMINI_API_KEY_19", "")
    settings = Settings(gemini_api_key="primary")
    assert settings.gemini_api_keys() == [
        ("PRIMARY", "primary"), ("GEMINI_API_KEY_2", "two"), ("GEMINI_API_KEY_10", "ten"),
    ]


def test_key_discovery_supports_fifteen_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for number in range(1, 16):
        monkeypatch.setenv(f"GEMINI_API_KEY_{number}", f"key-{number}")
    assert len(Settings(gemini_api_key="primary").gemini_api_keys()) == 16


def test_fallback_succeeds_after_rate_limited_primary() -> None:
    async def run() -> str:
        manager = GeminiKeyManager([("PRIMARY", "one"), ("GEMINI_API_KEY_1", "two")], max_retries=2,
                                   client_factory=lambda key: key)

        async def request(client: str) -> str:
            if client == "one":
                raise ProviderError("rate limit", 429)
            return client

        return await manager.run(request)

    assert asyncio.run(run()) == "two"


def test_all_credentials_unavailable_returns_structured_service_failure() -> None:
    async def run() -> None:
        manager = GeminiKeyManager([("PRIMARY", "one"), ("GEMINI_API_KEY_1", "two")], max_retries=2,
                                   client_factory=lambda key: key)

        async def request(_: str) -> str:
            raise ProviderError("invalid api key", 401)

        with pytest.raises(GeminiServiceUnavailable):
            await manager.run(request)

    asyncio.run(run())


def test_credential_recovers_after_cooldown() -> None:
    async def run() -> str:
        manager = GeminiKeyManager([("PRIMARY", "one")], max_retries=1, rate_limit_cooldown_seconds=1,
                                   client_factory=lambda key: key)

        async def rate_limited(_: str) -> str:
            raise ProviderError("rate limit", 429)

        with pytest.raises(GeminiServiceUnavailable):
            await manager.run(rate_limited)
        manager._states[0].cooldown_until = None  # simulate elapsed time without a slow test
        return await manager.run(lambda client: asyncio.sleep(0, result=client))

    assert asyncio.run(run()) == "one"


def test_provider_overload_retries_same_credential_and_counts_attempts() -> None:
    async def run() -> tuple[str, dict[str, int]]:
        manager = GeminiKeyManager([("PRIMARY", "one"), ("FALLBACK", "two")], max_retries=2,
                                   client_factory=lambda key: key)
        calls = 0

        async def request(client: str) -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise ProviderError("model is experiencing high demand", 503)
            return client

        result = await manager.run(request)
        return result, manager.run_stats

    assert asyncio.run(run()) == ("one", {"attempts": 2, "failovers": 0})


@pytest.mark.parametrize(("status", "detail", "category", "message"), [
    (400, "Invalid response schema", "invalid_request", "schema and parameters"),
    (400, "The specified schema produces a constraint that has too many states for serving",
     "schema_too_complex", "complexity"),
    (404, "models/example is not found", "model_not_found", "GEMINI_MODEL"),
    (503, "high demand", "provider_overload", "busy"),
    (504, "gateway timeout", "provider_timeout", "timed out"),
])
def test_provider_errors_are_distinguished(status: int, detail: str, category: str, message: str) -> None:
    async def run() -> None:
        manager = GeminiKeyManager([("PRIMARY", "one")], max_retries=1,
                                   client_factory=lambda key: key)

        async def request(_: str) -> str:
            raise ProviderError(detail, status)

        with pytest.raises(GeminiServiceUnavailable) as failure:
            await manager.run(request)
        assert failure.value.category == category
        assert message in str(failure.value)

    asyncio.run(run())


def test_gateway_timeout_is_reported_without_spending_extraction_budget_on_retry() -> None:
    async def run() -> None:
        manager = GeminiKeyManager([("PRIMARY", "one")], max_retries=2,
                                   client_factory=lambda key: key)
        calls = 0

        async def request(_: str) -> str:
            nonlocal calls
            calls += 1
            raise ProviderError("Gateway Timeout", 504)

        with pytest.raises(GeminiServiceUnavailable) as failure:
            await manager.run(request)
        assert failure.value.category == "provider_timeout"
        assert calls == 1
        assert manager.run_stats["attempts"] == 1

    asyncio.run(run())


def test_manager_timeout_finishes_before_extraction_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(analysis_deadline_seconds=90, analysis_extraction_budget_seconds=60,
                        gemini_request_timeout_seconds=50, gemini_total_timeout_seconds=60)
    monkeypatch.setattr("app.dependencies.get_settings", lambda: settings)
    get_gemini_manager.cache_clear()
    try:
        manager = get_gemini_manager((("PRIMARY", "test-key"),))
        assert manager._request_timeout == 50
        assert manager._total_timeout == 59
    finally:
        get_gemini_manager.cache_clear()
