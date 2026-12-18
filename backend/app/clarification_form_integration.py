"""Integration layer between Option B analysis/project ledger and Clarification Forms."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.analysis.project_ledger import ProjectRequirementRecord
from app.schemas import AnalysisResponse, ClarificationQuestion

PROVENANCE_METADATA_KEY = "_integration_provenance"
PROVENANCE_SCHEMA_VERSION = 1


class RequirementRevisionRef(BaseModel):
    stable_id: str
    history_length: int
    fingerprint: str
    lifecycle: str = "active"


class QuestionProvenance(BaseModel):
    schema_version: int = PROVENANCE_SCHEMA_VERSION
    source_type: Literal["project_ledger", "analysis_run"]
    project_id: str
    analysis_run_id: str | None = None
    source_question_id: str
    stable_requirement_ids: list[str] = Field(default_factory=list)
    requirement_revisions: list[RequirementRevisionRef] = Field(default_factory=list)
    ambiguity: str = "missing"
    blocking: bool = False
    linkage_status: Literal["verified", "needs_review", "unlinked", "stale"] = "verified"
    warnings: list[str] = Field(default_factory=list)
    original_snapshot: dict[str, Any] = Field(default_factory=dict)


def requirement_fingerprint(record: ProjectRequirementRecord) -> str:
    payload = {
        "stable_id": record.stable_id,
        "statement": record.requirement.statement,
        "category": record.requirement.category.value,
        "status": record.requirement.status.value,
        "modality": record.requirement.modality,
        "polarity": record.requirement.polarity,
        "lifecycle": record.lifecycle,
        "history_length": len(record.history),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def ledger_fingerprint(snapshot: list[dict] | None) -> str:
    records = [ProjectRequirementRecord.model_validate(item) for item in (snapshot or [])]
    payload = [
        {
            "stable_id": r.stable_id,
            "lifecycle": r.lifecycle,
            "history_length": len(r.history),
            "fp": requirement_fingerprint(r),
        }
        for r in sorted(records, key=lambda item: item.stable_id)
    ]
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def strip_untrusted_provenance(source_metadata: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(source_metadata, dict):
        return {}
    return {k: v for k, v in source_metadata.items() if k != PROVENANCE_METADATA_KEY}


def get_question_provenance(source_metadata: dict[str, Any] | None) -> QuestionProvenance | None:
    if not isinstance(source_metadata, dict):
        return None
    raw = source_metadata.get(PROVENANCE_METADATA_KEY)
    if not isinstance(raw, dict):
        return None
    try:
        return QuestionProvenance.model_validate(raw)
    except Exception:
        return None


def attach_provenance(source_metadata: dict[str, Any] | None, provenance: QuestionProvenance) -> dict[str, Any]:
    cleaned = strip_untrusted_provenance(source_metadata)
    cleaned[PROVENANCE_METADATA_KEY] = provenance.model_dump(mode="json")
    return cleaned


def _resolve_current_record(
    stable_id: str,
    by_id: dict[str, ProjectRequirementRecord],
) -> tuple[ProjectRequirementRecord | None, list[str]]:
    warnings: list[str] = []
    record = by_id.get(stable_id)
    if record is None:
        return None, [f"Requirement {stable_id} is no longer in the project ledger."]
    visited = {stable_id}
    while record.lifecycle == "superseded" and record.superseded_by:
        next_id = record.superseded_by
        if next_id in visited or next_id not in by_id:
            break
        visited.add(next_id)
        warnings.append(f"Requirement {stable_id} was superseded by {next_id}.")
        record = by_id[next_id]
    if record.lifecycle == "rejected":
        warnings.append(f"Requirement {record.stable_id} was rejected.")
    elif record.lifecycle == "superseded":
        warnings.append(f"Requirement {record.stable_id} was superseded.")
    return record, warnings


def build_question_provenance(
    *,
    project_id: str,
    source_type: Literal["project_ledger", "analysis_run"],
    question: ClarificationQuestion,
    ledger_snapshot: list[dict] | None,
    analysis_run_id: str | None = None,
    analysis_response: AnalysisResponse | None = None,
    question_snapshot: dict[str, Any] | None = None,
) -> QuestionProvenance:
    """Resolve question requirement references into verified stable project provenance."""
    records = [ProjectRequirementRecord.model_validate(item) for item in (ledger_snapshot or [])]
    by_id = {item.stable_id: item for item in records}
    warnings: list[str] = []
    stable_ids: list[str] = []
    revisions: list[RequirementRevisionRef] = []

    if source_type == "project_ledger":
        candidate_ids = list(question.requirement_ids)
    else:
        if analysis_response is None:
            raise ValueError("analysis_response is required when source_type is analysis_run")
        local_map = {req.id: req.stable_id for req in analysis_response.requirements}
        candidate_ids = []
        for req_id in question.requirement_ids:
            if req_id not in local_map:
                warnings.append(f"Unknown requirement reference {req_id} in analysis run {analysis_run_id}.")
                continue
            mapped = local_map[req_id]
            if not mapped:
                warnings.append(f"Legacy requirement {req_id} in analysis run {analysis_run_id} has no stable ID.")
                continue
            candidate_ids.append(mapped)

    seen_stable: set[str] = set()
    stale = False
    for sid in candidate_ids:
        record, rec_warnings = _resolve_current_record(sid, by_id)
        warnings.extend(rec_warnings)
        if record is None:
            stale = True
            continue
        if record.lifecycle in {"rejected", "superseded"}:
            stale = True
        if record.stable_id not in seen_stable:
            seen_stable.add(record.stable_id)
            stable_ids.append(record.stable_id)
            revisions.append(
                RequirementRevisionRef(
                    stable_id=record.stable_id,
                    history_length=len(record.history),
                    fingerprint=requirement_fingerprint(record),
                    lifecycle=record.lifecycle,
                )
            )

    if not question.requirement_ids:
        linkage_status: Literal["verified", "needs_review", "unlinked", "stale"] = "unlinked"
    elif not stable_ids or stale:
        linkage_status = "stale"
    else:
        linkage_status = "verified"

    return QuestionProvenance(
        schema_version=PROVENANCE_SCHEMA_VERSION,
        source_type=source_type,
        project_id=project_id,
        analysis_run_id=analysis_run_id,
        source_question_id=question.id,
        stable_requirement_ids=stable_ids,
        requirement_revisions=revisions,
        ambiguity=question.ambiguity,
        blocking=question.blocking,
        linkage_status=linkage_status,
        warnings=list(dict.fromkeys(warnings)),
        original_snapshot=question_snapshot or {},
    )


def mark_provenance_on_edit(
    source_metadata: dict[str, Any] | None,
    *,
    old_text: str,
    new_text: str,
    old_type: str,
    new_type: str,
    old_options: list[dict] | None,
    new_options: list[dict] | None,
) -> dict[str, Any]:
    """Preserve frozen provenance and flag linkage_status='needs_review' on substantive edits."""
    prov = get_question_provenance(source_metadata)
    if prov is None:
        return dict(source_metadata or {})
    substantive_change = (
        old_text.strip() != new_text.strip()
        or old_type != new_type
        or (old_options or []) != (new_options or [])
    )
    if substantive_change and prov.linkage_status == "verified":
        prov = prov.model_copy(
            update={
                "linkage_status": "needs_review",
                "warnings": list(dict.fromkeys([
                    *prov.warnings,
                    "Question was substantively edited after generation; review requirement linkage.",
                ])),
            }
        )
    return attach_provenance(source_metadata, prov)


def sanitize_provenance_for_duplicate(source_metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Mark duplicated draft question provenance as needing review rather than freshly verified."""
    prov = get_question_provenance(source_metadata)
    if prov is None:
        return strip_untrusted_provenance(source_metadata)
    if prov.linkage_status == "verified":
        prov = prov.model_copy(
            update={
                "linkage_status": "needs_review",
                "warnings": list(dict.fromkeys([
                    *prov.warnings,
                    "Duplicated draft question; confirm requirement linkage before publishing.",
                ])),
            }
        )
    return attach_provenance(source_metadata, prov)


def check_provenance_freshness(
    prov: QuestionProvenance,
    ledger_snapshot: list[dict] | None,
) -> tuple[bool, list[str]]:
    """Verify whether a question's linked requirements are still current in the project ledger."""
    if prov.linkage_status == "unlinked":
        return True, []
    records = [ProjectRequirementRecord.model_validate(item) for item in (ledger_snapshot or [])]
    by_id = {item.stable_id: item for item in records}
    warnings: list[str] = []
    fresh = prov.linkage_status == "verified"
    if prov.linkage_status == "needs_review":
        warnings.append("Question was edited or duplicated; linkage needs review.")
    for rev in prov.requirement_revisions:
        current = by_id.get(rev.stable_id)
        if current is None:
            warnings.append(f"Linked requirement {rev.stable_id} is missing from project ledger.")
            fresh = False
            continue
        if current.lifecycle in {"rejected", "superseded"}:
            warnings.append(f"Linked requirement {rev.stable_id} is {current.lifecycle}.")
            fresh = False
        elif len(current.history) != rev.history_length or requirement_fingerprint(current) != rev.fingerprint:
            warnings.append(f"Linked requirement {rev.stable_id} changed since question generation.")
            fresh = False
    return fresh, list(dict.fromkeys(warnings))
