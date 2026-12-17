"""Structured per-stage telemetry for the analysis pipeline.

Pure stdlib (logging + time); drop-in path to OpenTelemetry later. Emits one
JSON line per analysis run with the fields needed to tune `analysis_max_revisions`
and `analysis_revision_flag_threshold` from evidence rather than guesswork.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any


_logger = logging.getLogger("briefready.pipeline.telemetry")


@dataclass
class PipelineTelemetry:
    source_id: str
    stages: dict[str, float] = field(default_factory=dict)
    counters: dict[str, Any] = field(default_factory=dict)
    _starts: dict[str, float] = field(default_factory=dict)

    def start(self, stage: str) -> None:
        self._starts[stage] = perf_counter()

    def stop(self, stage: str) -> None:
        start = self._starts.pop(stage, None)
        if start is None:
            return
        self.stages[stage] = round((perf_counter() - start) * 1000, 2)

    def set(self, key: str, value: Any) -> None:
        self.counters[key] = value

    def emit(self) -> None:
        payload = {"source_id": self.source_id, "stages_ms": self.stages, **self.counters}
        _logger.info("pipeline_run %s", json.dumps(payload, sort_keys=True))
