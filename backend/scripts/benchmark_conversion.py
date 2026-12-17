"""Measure conversion performance without fabricating unavailable measurements.

Run from backend with `python scripts/benchmark_conversion.py`. Optional formats
and Whisper are reported as ``unexecuted`` when their dependencies are absent.
The JSON output is suitable for attaching to a deployment review.
"""

from __future__ import annotations

import argparse
import json
import platform
import struct
import os
import sys
import time
import tracemalloc
from pathlib import Path

# Running the file directly from ``backend/scripts`` does not put the backend
# package root on sys.path, so make the documented command work without an
# editable install.
sys.path.insert(0, os.fspath(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.converters import ConversionService, create_default_registry
from app.converters.errors import ConversionError


def wav_bytes(seconds: float) -> bytes:
    rate = 16_000; data_size = int(rate * seconds) * 2
    return b"RIFF" + struct.pack("<I", 36 + data_size) + b"WAVE" + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, rate, rate * 2, 2, 16) + struct.pack("<4sI", b"data", data_size) + b"\x00" * data_size


def measure(service: ConversionService, payload: bytes, **kwargs: object) -> dict[str, object]:
    expected_audio_seconds = kwargs.pop("_expected_audio_seconds", None)
    tracemalloc.start(); started = time.perf_counter()
    try:
        result = service.convert_bytes(payload, **kwargs)
    except ConversionError as exc:
        return {"status": "unexecuted", "reason": exc.code + ": " + exc.message}
    finally:
        elapsed = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
    measurement: dict[str, object] = {"status": "measured", "latency_seconds": elapsed, "peak_python_bytes": peak, "characters": result.character_count}
    if expected_audio_seconds is not None:
        measurement["audio_real_time_factor"] = elapsed / float(expected_audio_seconds)
    try:
        import psutil
        measurement["process_rss_after_bytes"] = psutil.Process().memory_info().rss
        measurement["process_memory_note"] = "RSS sampled after conversion; not a platform peak"
    except ImportError:
        measurement["process_memory"] = {"status": "unexecuted", "reason": "psutil not installed"}
    return measurement


def main() -> int:
    parser = argparse.ArgumentParser(); parser.add_argument("--repeats", type=int, default=3); args = parser.parse_args()
    service = ConversionService(create_default_registry(), settings=Settings(analysis_provider="mock"))
    report: dict[str, object] = {"hardware": {"platform": platform.platform(), "python": sys.version, "processor": platform.processor()}, "measurements": {}}
    measurements = report["measurements"]
    assert isinstance(measurements, dict)
    for name, payload, kwargs in [("text", b"# Benchmark\n\nA mandatory requirement.", {"filename": "x.md"}), ("csv", b"a,b\n1,2\n", {"filename": "x.csv"})]:
        measurements[name] = [measure(service, payload, **kwargs) for _ in range(args.repeats)]
    for pages in (1, 5, 10):
        try:
            import fitz
            document = fitz.open()
            for page_no in range(pages): document.new_page().insert_text((72, 72), f"Page {page_no + 1}: mandatory deadline 2027-03-15")
            payload = document.tobytes(); document.close()
            measurements[f"pdf_{pages}_pages"] = [measure(service, payload, filename="x.pdf") for _ in range(args.repeats)]
        except ImportError:
            measurements[f"pdf_{pages}_pages"] = [{"status": "unexecuted", "reason": "pymupdf not installed"}]
    for seconds in (1.0, 5.0, 10.0):
        values = [measure(service, wav_bytes(seconds), filename="x.wav", source_type_hint="voice", _expected_audio_seconds=seconds) for _ in range(args.repeats)]
        for index, value in enumerate(values):
            value["whisper_phase"] = "cold_start" if index == 0 else "warm_start"
        measurements[f"audio_{seconds:g}_seconds"] = values
    print(json.dumps(report, indent=2, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
