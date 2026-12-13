import asyncio

import pytest

from app.analysis.gemini_manager import GeminiKeyManager, GeminiServiceUnavailable
from app.config import Settings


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
