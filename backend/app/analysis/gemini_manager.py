"""Centralized, concurrency-safe Gemini credential selection and failover."""

import asyncio
from contextvars import ContextVar
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
from time import monotonic
from typing import Any, TypeVar
import httpx


logger = logging.getLogger("briefready.gemini")
T = TypeVar("T")


class GeminiServiceUnavailable(RuntimeError):
    """No eligible Gemini credential could serve a request."""

    def __init__(self, message: str, category: str = "provider_unavailable") -> None:
        super().__init__(message)
        self.category = category


@dataclass
class CredentialState:
    identifier: str
    key: str
    client: Any | None = None
    disabled: bool = False
    cooldown_until: datetime | None = None
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    consecutive_failures: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    last_failure_category: str | None = None

    def eligible(self, now: datetime) -> bool:
        return not self.disabled and (self.cooldown_until is None or self.cooldown_until <= now)


class GeminiKeyManager:
    """Owns Gemini clients and selects only eligible credentials.

    A successful fallback becomes preferred.  Keys that fail due to a malformed
    model response are deliberately *not* penalized: output quality is distinct
    from credential health.
    """

    def __init__(self, keys: list[tuple[str, str]], *, max_retries: int = 3,
                 request_timeout_seconds: float = 60, total_timeout_seconds: float = 180,
                 rate_limit_cooldown_seconds: float = 60,
                 client_factory: Callable[[str], Any] | None = None) -> None:
        self._states = [CredentialState(identifier=name, key=key) for name, key in keys]
        self._max_attempts = max(1, max_retries)
        self._request_timeout = max(1.0, request_timeout_seconds)
        self._total_timeout = max(self._request_timeout, total_timeout_seconds)
        self._rate_limit_cooldown = max(1.0, rate_limit_cooldown_seconds)
        self._client_factory = client_factory
        self._preferred_index = 0
        self._lock = asyncio.Lock()
        self._run_stats: ContextVar[dict[str, int]] = ContextVar("gemini_run_stats", default={})
        logger.info("[GeminiManager] Initialized with %d unique credentials", len(self._states))

    @property
    def credential_count(self) -> int:
        return len(self._states)

    @property
    def request_timeout_ms(self) -> int:
        """SDK HttpOptions expects milliseconds, unlike application settings."""
        return int(self._request_timeout * 1000)

    @property
    def run_stats(self) -> dict[str, int]:
        return dict(self._run_stats.get())

    async def run(self, operation: Callable[[Any], Awaitable[T]]) -> T:
        if not self._states:
            raise GeminiServiceUnavailable("Gemini is not configured")
        deadline = monotonic() + self._total_timeout
        attempted: set[int] = set()
        self._run_stats.set({"attempts": 0, "failovers": 0})
        last_error: Exception | None = None
        last_category = "provider_unavailable"
        for _ in range(self._max_attempts):
            index = await self._select_eligible(attempted)
            if index is None or monotonic() >= deadline:
                break
            attempted.add(index)
            self._run_stats.set({"attempts": len(attempted), "failovers": max(0, len(attempted) - 1)})
            state = self._states[index]
            try:
                client = await self._client_for(state)
                if len(attempted) > 1:
                    logger.info("[GeminiManager] Selecting eligible fallback credential %s", state.identifier)
                logger.info("[GeminiManager] Request started using %s", state.identifier)
                async with asyncio.timeout(min(self._request_timeout, max(0.1, deadline - monotonic()))):
                    result = await operation(client)
            except Exception as exc:
                last_error = exc
                category, credential_specific, cooldown, permanent = self._classify_failure(exc)
                last_category = category
                if not credential_specific:
                    logger.warning("[GeminiManager] Request failed (%s); not rotating credentials", category)
                    raise GeminiServiceUnavailable(
                        "Gemini could not complete this request; please try again shortly", category) from exc
                await self._record_failure(index, category, cooldown, permanent)
                continue
            await self._record_success(index)
            return result
        logger.error("[GeminiManager] Complete service unavailability after %d attempt(s)", len(attempted))
        raise GeminiServiceUnavailable("Gemini is temporarily unavailable; please try again shortly",
                                       last_category) from last_error

    async def _select_eligible(self, attempted: set[int]) -> int | None:
        async with self._lock:
            now = datetime.now(timezone.utc)
            count = len(self._states)
            for offset in range(count):
                index = (self._preferred_index + offset) % count
                if index not in attempted and self._states[index].eligible(now):
                    return index
            return None

    async def _client_for(self, state: CredentialState) -> Any:
        if state.client is None:
            if self._client_factory is not None:
                state.client = self._client_factory(state.key)
            else:
                from google import genai
                state.client = genai.Client(api_key=state.key)
        return state.client

    async def _record_success(self, index: int) -> None:
        async with self._lock:
            state = self._states[index]
            state.last_success_at = datetime.now(timezone.utc)
            state.successful_requests += 1
            state.consecutive_failures = 0
            state.last_failure_category = None
            state.cooldown_until = None
            self._preferred_index = index
            logger.info("[GeminiManager] Request completed successfully using %s", state.identifier)

    async def _record_failure(self, index: int, category: str, cooldown: float | None, permanent: bool) -> None:
        async with self._lock:
            state = self._states[index]
            state.last_failure_at = datetime.now(timezone.utc)
            state.failed_requests += 1
            state.consecutive_failures += 1
            state.last_failure_category = category
            state.disabled = permanent
            if cooldown is not None:
                state.cooldown_until = state.last_failure_at + timedelta(seconds=cooldown)
            logger.warning("[GeminiManager] %s unavailable (%s)%s", state.identifier, category,
                           " permanently disabled" if permanent else "")

    def _classify_failure(self, exc: Exception) -> tuple[str, bool, float | None, bool]:
        text = str(exc).lower()
        status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        try:
            status = int(status) if status is not None else None
        except (TypeError, ValueError):
            status = None
        if status in {401, 403} or any(word in text for word in ("api key", "authentication", "permission denied", "unauthenticated", "invalid key")):
            return "credential_auth", True, None, True
        if status == 429 or "rate limit" in text or "resource exhausted" in text:
            # A project-wide quota is not a cue to rotate credentials.
            if "project" in text or "billing" in text:
                return "project_quota", False, None, False
            headers = getattr(exc, "headers", {}) or {}
            try:
                retry_after = float(headers.get("retry-after", headers.get("Retry-After", "")))
            except (TypeError, ValueError):
                retry_after = self._rate_limit_cooldown
            return "rate_limited", True, max(1.0, retry_after), False
        if status in {500, 502, 503, 504} or isinstance(exc, (TimeoutError, ConnectionError,
                                                               asyncio.TimeoutError, httpx.ConnectError,
                                                               httpx.TimeoutException)):
            # Another key cannot cure model overload or a network outage.
            return ("network_failure" if isinstance(exc, (ConnectionError, httpx.ConnectError)) else
                    "provider_overload" if status in {500, 502, 503, 504} else
                    "provider_timeout"), False, None, False
        if status in {400, 404, 422}:
            return "invalid_request", False, None, False
        if isinstance(exc, ValueError):
            return "malformed_output", False, None, False
        # Validation and bad prompts are request-specific; retrying every key is unsafe.
        return "request_or_response", False, None, False
