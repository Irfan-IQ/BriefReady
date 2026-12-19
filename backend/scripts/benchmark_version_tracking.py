"""Offline exact comparison timing for representative synthetic snapshots."""

import asyncio
from hashlib import sha256
from statistics import mean
from time import perf_counter

from app.models import ProjectVersion
from app.project_versions import _json_bytes
from app.version_tracking.comparison import compare_versions
from app.version_tracking.snapshots import CanonicalSnapshot, SnapshotRequirement, snapshot_digest


def version(count: int, operation_id: str) -> ProjectVersion:
    snapshot = CanonicalSnapshot(project_id="benchmark", project_type="software", requirements=[
        SnapshotRequirement(stable_id=f"req-{index}", statement=f"Feature {index} is required.",
                            category="feature", status="confirmed", lifecycle="active", modality="required",
                            polarity="positive", verification={"state": "supported"}, evidence=[],
                            source_references=[], conflicts_with=[], superseded_by=None,
                            review_reason="", last_event=None)
        for index in range(count)
    ])
    digest = snapshot_digest(snapshot)
    key = "server:" + sha256(_json_bytes(["benchmark", "checkpoint", operation_id])).hexdigest()
    return ProjectVersion(id=operation_id, project_id="benchmark", created_by_user_id="benchmark",
                          version_number=1, title="Benchmark", description="", snapshot_format="project_requirement_ledger",
                          schema_version=1, snapshot_json=snapshot.model_dump(mode="json"), content_digest=digest,
                          source_metadata={"trigger": "checkpoint", "operation_id": operation_id},
                          idempotency_key=key, idempotency_digest=digest)


def main() -> None:
    for count, repetitions in ((20, 100), (200, 20)):
        base, target = version(count, f"base-{count}"), version(count, f"target-{count}")
        samples = []
        for _ in range(repetitions):
            started = perf_counter()
            asyncio.run(compare_versions(base, target))
            samples.append((perf_counter() - started) * 1000)
        ordered = sorted(samples)
        print(f"{count} requirements: mean={mean(samples):.2f}ms p95={ordered[int(0.95 * (len(ordered) - 1))]:.2f}ms n={repetitions}")


if __name__ == "__main__":
    main()
