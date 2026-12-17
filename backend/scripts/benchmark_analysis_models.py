"""Run the same representative extraction requests against configured Gemini models.

Usage: python -m scripts.benchmark_analysis_models --models gemini-3.8-flash gemini-3.5-flash
Requires a configured GEMINI_API_KEY. Prints measurements, never source text or credentials.
"""

import argparse
import asyncio
import json
from time import perf_counter

from app.analysis.gemini_manager import GeminiKeyManager
from app.analysis.gemini_provider import LiveGeminiProvider
from app.analysis.ledger import AtomicExtraction, build_ledger
from app.analysis.segments import segment_source
from app.config import get_settings


SAMPLES = [
    "Build a shop where customers browse products and place orders. Do not require customer accounts. Staff can update inventory. Budget is $5,000.",
    "Create a scheduling portal. Patients may request appointments, but staff must approve them. Launch by June 1, 2027 is preferred. Do not store payment details.",
]


async def benchmark(models: list[str]) -> list[dict]:
    settings = get_settings()
    keys = settings.gemini_api_keys()
    if not keys:
        raise SystemExit("Configure GEMINI_API_KEY before running the live benchmark")
    rows = []
    for model in models:
        manager = GeminiKeyManager(keys, max_retries=1,
                                   request_timeout_seconds=settings.gemini_request_timeout_seconds,
                                   total_timeout_seconds=settings.gemini_total_timeout_seconds)
        provider = LiveGeminiProvider(manager, model)
        for index, source in enumerate(SAMPLES, 1):
            segments = segment_source(source, "benchmark")
            numbered = "\n".join(f"[{item.id}] {item.normalized_text}" for item in segments)
            started = perf_counter()
            row = {"model": model, "sample": index}
            try:
                result = await asyncio.wait_for(provider.extract(numbered),
                                                settings.analysis_extraction_budget_seconds)
                if not isinstance(result, AtomicExtraction):
                    raise ValueError("Non-atomic extraction")
                ledger, warnings = build_ledger(result, segments)
                row.update(status="ok", requirements=len(ledger.requirements),
                           quarantined=len(warnings), usage=provider.last_usage)
            except Exception as exc:
                row.update(status="failed", failure_type=type(exc).__name__)
            row["duration_ms"] = round((perf_counter() - started) * 1000, 2)
            rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=["gemini-3.8-flash", "gemini-3.5-flash"])
    args = parser.parse_args()
    print(json.dumps(asyncio.run(benchmark(args.models)), indent=2))
