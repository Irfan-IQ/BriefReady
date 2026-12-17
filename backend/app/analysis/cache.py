"""In-memory TTL cache for AnalysisResponse keyed by normalized input hash.

Bounded LRU with a 15-minute TTL. Not safe across workers; good enough for
single-process deployments and demo traffic to avoid re-running the whole
pipeline for the same client text.
"""

import hashlib
from uuid import uuid4
import threading
from collections import OrderedDict
from time import monotonic

from app.schemas import AnalysisResponse


_MAX_ENTRIES = 128
_TTL_SECONDS = 15 * 60


class _TTLCache:
    def __init__(self, max_entries: int = _MAX_ENTRIES, ttl: float = _TTL_SECONDS) -> None:
        self._store: OrderedDict[str, tuple[float, AnalysisResponse]] = OrderedDict()
        self._lock = threading.Lock()
        self._max = max_entries
        self._ttl = ttl

    def get(self, key: str) -> AnalysisResponse | None:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, response = entry
            if expires_at < monotonic():
                self._store.pop(key, None)
                return None
            self._store.move_to_end(key)
            return response

    def put(self, key: str, value: AnalysisResponse) -> None:
        with self._lock:
            self._store[key] = (monotonic() + self._ttl, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


_cache = _TTLCache()


def cache_key(source_text: str, project_context: str, *, scope: str = "", configuration: str = "") -> str:
    h = hashlib.sha256()
    h.update(source_text.encode("utf-8"))
    h.update(b"\x00")
    h.update(project_context.encode("utf-8"))
    h.update(b"\x00")
    h.update(scope.encode("utf-8"))
    h.update(b"\x00")
    h.update(configuration.encode("utf-8"))
    return h.hexdigest()


def get_cached(key: str) -> AnalysisResponse | None:
    response = _cache.get(key)
    return response.model_copy(deep=True, update={"analysis_id": str(uuid4())}) if response else None


def set_cached(key: str, value: AnalysisResponse) -> None:
    _cache.put(key, value)


def clear_cache() -> None:
    _cache.clear()
