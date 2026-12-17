"""Run labelled local-model verification and print measured latency and RSS."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from time import perf_counter

from app.analysis.hybrid_verification import verify_ledger
from app.analysis.ledger import AtomicExtraction, build_ledger
from app.analysis.segments import segment_source
from app.analysis.semantic_runtime import get_semantic_models
from app.config import Settings
from app.schemas import VerificationReport


def rss_mb() -> float | None:
    try:
        import psutil
        return round(psutil.Process(os.getpid()).memory_info().rss / 1024**2, 1)
    except ImportError:
        return None


async def evaluate(fixtures: list[dict], settings: Settings) -> dict:
    embedder, nli = get_semantic_models(settings)
    durations = []
    correct = 0
    total = 0
    peak_rss = rss_mb()
    details = []
    for fixture in fixtures:
        segments = segment_source(fixture["source"], "evaluation")
        ledger, warnings = build_ledger(AtomicExtraction.model_validate({"requirements": fixture["requirements"]}), segments)
        if warnings:
            raise ValueError(warnings)
        start = perf_counter()
        report = await verify_ledger(ledger, VerificationReport(status="passed"), settings, embedder, nli)
        elapsed = round((perf_counter() - start) * 1000, 2)
        durations.append(elapsed)
        measured = rss_mb()
        if measured is not None:
            peak_rss = max(peak_rss or measured, measured)
        expected = fixture["expected_states"]
        actual = [item.state for item in report.requirement_results]
        correct += sum(left == right for left, right in zip(actual, expected, strict=True))
        total += len(expected)
        details.append({"name": fixture["name"], "expected": expected, "actual": actual,
                        "omissions": sum(item.state == "potential_omission" for item in report.coverage_findings),
                        "latency_ms": elapsed, "semantic_available": report.semantic_available})
    return {"accuracy": correct / total if total else None, "cases": total,
            "cold_first_ms": durations[0] if durations else None,
            "warm_mean_ms": round(sum(durations[1:]) / len(durations[1:]), 2) if len(durations) > 1 else None,
            "peak_rss_mb": peak_rss, "results": details}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=Path("scripts/semantic_fixtures.json"))
    parser.add_argument("--model-root", default="models/semantic")
    args = parser.parse_args()
    settings = Settings(semantic_mode="required", semantic_model_root=args.model_root)
    fixtures = json.loads(args.fixtures.read_text(encoding="utf-8"))
    result = asyncio.run(evaluate(fixtures, settings))
    print(json.dumps(result, indent=2))
    if not all(row["semantic_available"] for row in result["results"]):
        raise SystemExit("Local semantic assets are unavailable; no model accuracy was measured")


if __name__ == "__main__":
    main()
