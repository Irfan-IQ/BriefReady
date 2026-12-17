"""Summarize real pipeline_run JSON log lines. No synthetic measurements."""

import argparse
import json
import statistics
from pathlib import Path


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (position - low), 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    records = []
    for line in args.log.read_text(encoding="utf-8").splitlines():
        marker = "pipeline_run "
        if marker not in line:
            continue
        try:
            records.append(json.loads(line.split(marker, 1)[1]))
        except json.JSONDecodeError:
            continue
    if not records:
        raise SystemExit("No pipeline_run records found")
    stage_names = sorted({name for record in records for name in record.get("stages_ms", {})})
    stages = {}
    for name in stage_names:
        values = [record["stages_ms"][name] for record in records if name in record.get("stages_ms", {})]
        stages[name] = {"count": len(values), "median_ms": percentile(values, 0.5), "p95_ms": percentile(values, 0.95)}
    statuses = {status: sum(record.get("analysis_status", "unknown") == status for record in records)
                for status in sorted({record.get("analysis_status", "unknown") for record in records})}
    calls = [record.get("provider_attempts", 0) + record.get("revision_attempts", 0) for record in records]
    print(json.dumps({"sample_count": len(records), "stages": stages, "statuses": statuses,
                      "cache_hit_rate": round(sum(bool(record.get("cache_hit")) for record in records) / len(records), 4),
                      "mean_provider_attempts_plus_revisions": round(statistics.mean(calls), 2)}, indent=2))


if __name__ == "__main__":
    main()
