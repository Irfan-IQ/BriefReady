"""Opt-in live extraction timing; prints metadata only, never client text or keys."""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.analysis.gemini_manager import GeminiKeyManager, GeminiServiceUnavailable
from app.analysis.gemini_provider import LiveGeminiProvider
from app.analysis.ledger import AtomicExtraction
from app.analysis.segments import segment_source
from app.config import Settings


def failure_category(exc: Exception) -> str:
    if isinstance(exc, GeminiServiceUnavailable):
        return exc.category
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ValueError):
        return "invalid_response"
    return "provider_error"


async def diagnose(text: str, models: list[str], settings: Settings) -> list[dict]:
    numbered = "\n".join(f"[{segment.id}] {segment.normalized_text}"
                         for segment in segment_source(text, "diagnostic"))
    results = []
    for model in models:
        manager = GeminiKeyManager(settings.gemini_api_keys(), max_retries=1,
                                   request_timeout_seconds=settings.gemini_request_timeout_seconds,
                                   total_timeout_seconds=settings.gemini_total_timeout_seconds)
        provider = LiveGeminiProvider(manager, model)
        started = perf_counter()
        parsed = False
        category = "success"
        try:
            parsed = isinstance(await provider.extract(numbered), AtomicExtraction)
            if not parsed:
                category = "invalid_response"
        except Exception as exc:
            category = failure_category(exc)
        results.append({
            "model_id": model,
            "elapsed_ms": round((perf_counter() - started) * 1000, 2),
            "category": category,
            "parsed_atomic_extraction": parsed,
            "input_tokens": provider.last_usage.get("prompt_token_count"),
            "output_tokens": provider.last_usage.get("candidates_token_count"),
        })
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicitly authorize live Gemini calls")
    parser.add_argument("--input-file", type=Path, required=True, help="Local client document; never printed")
    parser.add_argument("--model", action="append", help="Model ID; repeat to compare choices")
    args = parser.parse_args()
    if not args.live:
        parser.error("Live calls require --live")
    settings = Settings()
    if not settings.gemini_api_keys():
        parser.error("Set GEMINI_API_KEY in your environment")
    text = args.input_file.read_text(encoding="utf-8")
    if not text.strip():
        parser.error("Input file is empty")
    print(json.dumps(asyncio.run(diagnose(text, args.model or [settings.gemini_model], settings)), indent=2))


if __name__ == "__main__":
    main()
