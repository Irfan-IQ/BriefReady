"""Measure local incremental project reconciliation on labelled synthetic conversations.

This exercises the deterministic no-model path only; it is not a provider accuracy
or deployed latency benchmark.
"""

import asyncio
import json
import statistics
from pathlib import Path
from time import perf_counter

from app.analysis.identity import assign_stable_ids
from app.analysis.project_ledger import resolve_project_requirement, update_project_ledger
from app.schemas import AnalysisResponse, ClientInput, ExtractedRequirement, SourceEvidence


CASES = Path(__file__).with_name("phase4_longitudinal.json")


def make_response(case_id, phase, items, source, previous):
    requirements = []
    for index, item in enumerate(items):
        quote = item["statement"]
        offset = source.find(quote)
        if offset < 0:
            raise ValueError(f"{case_id}: source does not contain {quote!r}")
        requirements.append(ExtractedRequirement(
            id=f"{phase}-{index}", category="feature", statement=quote,
            status="confirmed", confidence=0.8,
            evidence=[SourceEvidence(source_id=f"{case_id}-{phase}", quote=quote,
                                     start=offset, end=offset + len(quote))],
            modality=item.get("modality", "required"), polarity=item.get("polarity", "positive"),
            verification={"state": item.get("verification", "supported")},
        ))
    response = AnalysisResponse(analysis_id=f"{case_id}-{phase}", input=ClientInput(text=source),
                                requirements=requirements, extractor_results=[], questions=[], tasks=[],
                                stack_candidates=[], brief_markdown="")
    return assign_stable_ids(response, previous, case_id)


async def run_case(case):
    started = perf_counter()
    initial_text = " ".join(item["statement"] for item in case["initial"])
    initial = make_response(case["id"], "initial", case["initial"], initial_text, [])
    snapshot, _, _ = await update_project_ledger([], initial)
    before = {item["stable_id"]: item for item in snapshot}
    followup = make_response(case["id"], "followup", case["followup"], case["followup_text"], [initial])
    snapshot, _, _ = await update_project_ledger(snapshot, followup)
    if case.get("review_decision"):
        target = followup.requirements[0].stable_id
        snapshot = resolve_project_requirement(snapshot, target, case["review_decision"], 1, "reviewer")
    counts = {state: sum(item["lifecycle"] == state for item in snapshot)
              for state in ("active", "review", "superseded", "rejected")}
    preserved = sum(snapshot[index] == before[initial.requirements[index].stable_id]
                    for index, item in enumerate(case["initial"]) if item["tag"] in case["preserved"])
    preservation_total = len(case["preserved"])
    return {"id": case["id"], "passed": counts == case["expected"], "counts": counts,
            "preserved": preserved, "preservation_total": preservation_total,
            "duration_ms": round((perf_counter() - started) * 1000, 2)}


def main():
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    results = [asyncio.run(run_case(case)) for case in cases]
    preserved = sum(item["preserved"] for item in results)
    total = sum(item["preservation_total"] for item in results)
    durations = sorted(item["duration_ms"] for item in results)
    p95_position = (len(durations) - 1) * 0.95
    low = int(p95_position)
    p95 = durations[low] + (durations[min(low + 1, len(durations) - 1)] - durations[low]) * (p95_position - low)
    print(json.dumps({"mode": "local deterministic, no provider or semantic models",
                      "cases": len(cases), "reconciliation_success_rate":
                      round(sum(item["passed"] for item in results) / len(cases), 4),
                      "accepted_requirement_preservation_rate": round(preserved / total, 4) if total else None,
                      "median_ms": round(statistics.median(durations), 2), "p95_ms": round(p95, 2),
                      "results": results}, indent=2))


if __name__ == "__main__":
    main()
