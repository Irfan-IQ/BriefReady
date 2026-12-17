"""Per-identity token-bucket rate limiter.

In-memory and single-process; good enough to protect a shared Gemini quota
from one user bursting. For multi-worker deployments swap the storage for
Redis with the same `check_and_consume` contract.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from time import monotonic


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


class TokenBucketLimiter:
    def __init__(self, capacity: int = 10, refill_per_second: float = 10 / 60, *, max_buckets: int | None = None, bucket_ttl_seconds: float = 3600) -> None:
        """Default: 10 requests / 60 seconds per identity."""
        self._capacity = float(capacity)
        self._refill = refill_per_second
        self._buckets: dict[str, _Bucket] = {}
        self._lock = threading.Lock()
        self._max_buckets = max_buckets
        self._bucket_ttl = bucket_ttl_seconds

    def check_and_consume(self, identity: str, cost: float = 1.0) -> bool:
        now = monotonic()
        with self._lock:
            if self._max_buckets is not None and len(self._buckets) >= self._max_buckets and identity not in self._buckets:
                cutoff = now - self._bucket_ttl
                self._buckets = {key: value for key, value in self._buckets.items() if value.last_refill >= cutoff}
                if len(self._buckets) >= self._max_buckets:
                    oldest = min(self._buckets, key=lambda key: self._buckets[key].last_refill)
                    self._buckets.pop(oldest, None)
            bucket = self._buckets.get(identity)
            if bucket is None:
                bucket = _Bucket(tokens=self._capacity, last_refill=now)
                self._buckets[identity] = bucket
            elapsed = now - bucket.last_refill
            bucket.tokens = min(self._capacity, bucket.tokens + elapsed * self._refill)
            bucket.last_refill = now
            if bucket.tokens < cost:
                return False
            bucket.tokens -= cost
            return True


_analyze_limiter = TokenBucketLimiter()

_clarification_read_limiter = TokenBucketLimiter(capacity=60, refill_per_second=1, max_buckets=10000, bucket_ttl_seconds=900)
_clarification_submit_limiter = TokenBucketLimiter(capacity=10, refill_per_second=10 / 60, max_buckets=10000, bucket_ttl_seconds=900)


def analyze_limiter() -> TokenBucketLimiter:
    return _analyze_limiter


def clarification_limiter(kind: str) -> TokenBucketLimiter:
    return _clarification_submit_limiter if kind == "submit" else _clarification_read_limiter
