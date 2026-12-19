"""Read-only directional comparison of stored canonical project states."""

from __future__ import annotations

import re

from app.analysis.semantic_models import EmbeddingModel, NLIModel
from app.models import ProjectVersion
from app.project_versions import SnapshotValidationError
from app.version_tracking.capture import trusted_canonical_version
from app.version_tracking.conflicts import detect_conflicts, detect_semantic_conflicts
from app.version_tracking.contracts import ComparisonSummary, RequirementChange, VersionComparison
from app.version_tracking.graph import build_graph
from app.version_tracking.matching import Match, align_requirements
from app.version_tracking.snapshots import (CANONICAL_FORMAT, CANONICAL_SCHEMA_VERSION,
                                            SnapshotRequirement, snapshot_digest, validate_stored_snapshot)

MAX_COMPARE_REQUIREMENTS = 500


def _flags(a: SnapshotRequirement, b: SnapshotRequirement) -> list[str]:
    values = [
        ("statement", a.statement, b.statement), ("category", a.category, b.category),
        ("status", a.status, b.status), ("verification", (a.verification or {}).get("state"),
         (b.verification or {}).get("state")), ("lifecycle", a.lifecycle, b.lifecycle),
        ("modality", a.modality, b.modality), ("polarity", a.polarity, b.polarity),
        ("relationships", (a.superseded_by, a.conflicts_with), (b.superseded_by, b.conflicts_with)),
        ("evidence", [e.model_dump(mode="json") for e in a.evidence],
         [e.model_dump(mode="json") for e in b.evidence]),
    ]
    return [name for name, old, new in values if old != new]


def _classify(match: Match) -> RequirementChange:
    a, b = match.base, match.target
    flags = _flags(a, b)
    if match.method == "explicit_supersession" or (a.lifecycle != "superseded" and b.lifecycle == "superseded"):
        kind = "superseded"
    elif a.lifecycle != "rejected" and b.lifecycle == "rejected":
        kind = "rejected"
    elif ((a.status in {"unclear", "missing"} and b.status == "confirmed" and
           (b.verification or {}).get("state") == "supported") or
          (match.method == "semantic_clarification" and (b.verification or {}).get("state") == "supported")):
        kind = "clarified"
    elif any(flag != "evidence" for flag in flags):
        kind = "modified"
    else:
        kind = "common"
    explanation = {
        "superseded": "Earlier requirement was explicitly superseded.",
        "rejected": "Requirement proposal was rejected.",
        "clarified": "Requirement gained a more specific or confirmed state.",
        "modified": "Tracked requirement fields changed: " + ", ".join(flag for flag in flags if flag != "evidence") + ".",
        "common": "Tracked requirement state is unchanged.",
    }[kind]
    if kind in {"modified", "superseded"} and "budget" in a.statement.casefold() and "budget" in b.statement.casefold():
        money = re.compile(r"\b(INR|USD|EUR|GBP)\s*([\d,]+)", re.I)
        old_value, new_value = money.search(a.statement), money.search(b.statement)
        if (old_value and new_value and old_value.group(1).upper() == new_value.group(1).upper() and
                old_value.group(2) != new_value.group(2)):
            explanation = (f"Budget changed from {old_value.group(1).upper()} {old_value.group(2)} "
                           f"to {new_value.group(1).upper()} {new_value.group(2)}.")
    return RequirementChange(change_type=kind, match_method=match.method, base=a, target=b,
                             flags=flags, explanation=explanation, similarity_score=match.similarity)


async def compare_versions(base: ProjectVersion, target: ProjectVersion, *,
                           embedder: EmbeddingModel | None = None, nli: NLIModel | None = None,
                           deadline: float = 4.0, include_graph: bool = False,
                           match_similarity_threshold: float = 0.78,
                           conflict_similarity_threshold: float = 0.65,
                           conflict_nli_threshold: float = 0.75,
                           top_k: int = 4, entailment_threshold: float = 0.72,
                           graph_change_types: set[str] | None = None) -> VersionComparison:
    if base.project_id != target.project_id:
        raise SnapshotValidationError("versions belong to different projects")
    if not trusted_canonical_version(base) or not trusted_canonical_version(target):
        raise SnapshotValidationError("untrusted or manually created snapshot cannot be compared as canonical scope")
    before = validate_stored_snapshot(base.snapshot_json, base.project_id, base.snapshot_format, base.schema_version)
    after = validate_stored_snapshot(target.snapshot_json, target.project_id, target.snapshot_format, target.schema_version)
    if snapshot_digest(before) != base.content_digest or snapshot_digest(after) != target.content_digest:
        raise SnapshotValidationError("stored canonical snapshot digest does not match its content")
    if len(before.requirements) > MAX_COMPARE_REQUIREMENTS or len(after.requirements) > MAX_COMPARE_REQUIREMENTS:
        raise SnapshotValidationError("comparison exceeds maximum requirement count")
    matches, old_left, new_left, semantic_status, warnings, uncertain = await align_requirements(
        before.requirements, after.requirements, embedder, nli, deadline,
        similarity_threshold=match_similarity_threshold, top_k=top_k,
        entailment_threshold=entailment_threshold)
    changes = [_classify(match) for match in matches]
    changes += [RequirementChange(change_type="uncertain" if item.stable_id in uncertain else "removed",
                                  match_method="unresolved", base=item,
                                  explanation=("Possible semantic correspondence remains uncertain." if item.stable_id in uncertain
                                               else "Requirement is absent from target snapshot.")) for item in old_left]
    predecessors = {item.superseded_by: item.stable_id for item in after.requirements if item.superseded_by}
    changes += [RequirementChange(change_type="uncertain" if item.stable_id in uncertain else "added",
                                  match_method="unresolved", target=item,
                                  explanation=("Possible semantic correspondence remains uncertain." if item.stable_id in uncertain
                                               else f"Requirement replaces superseded {predecessors[item.stable_id]}."
                                               if item.stable_id in predecessors else
                                               "Requirement is new in target snapshot.")) for item in new_left]
    changes.sort(key=lambda item: (item.base.stable_id if item.base else item.target.stable_id,
                                   item.target.stable_id if item.target else ""))
    conflicts = detect_conflicts(before, after, changes)
    semantic_conflicts, conflict_warning = await detect_semantic_conflicts(
        after, conflicts, embedder, nli, deadline,
        similarity_threshold=conflict_similarity_threshold, nli_threshold=conflict_nli_threshold)
    conflicts.extend(semantic_conflicts)
    if conflict_warning:
        warnings.append(conflict_warning)
        if semantic_status == "available":
            semantic_status = "bounded" if "bound" in conflict_warning else "unavailable"
    counts = {name: sum(change.change_type == name for change in changes)
              for name in ("common", "added", "removed", "modified", "clarified", "superseded", "rejected", "uncertain")}
    summary = ComparisonSummary(**counts, unresolved_conflicts=sum(item.classification == "unresolved" for item in conflicts))
    result = VersionComparison(project_id=base.project_id, base_version_id=base.id, target_version_id=target.id,
                               snapshot_format=CANONICAL_FORMAT, schema_version=CANONICAL_SCHEMA_VERSION,
                               comparison_status="limited" if semantic_status in {"bounded", "timed_out", "unavailable"}
                               or (semantic_status == "off" and old_left and new_left) else "complete",
                               semantic_status=semantic_status, changes=changes, conflicts=conflicts,
                               summary=summary, warnings=warnings)
    if include_graph:
        result.graph = build_graph(result, change_types=graph_change_types)
    return result
