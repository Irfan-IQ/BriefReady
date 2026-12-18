"""Integration layer between Option B analysis/project ledger and Clarification Forms."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.analysis.project_ledger import ProjectRequirementRecord, project_outputs, render_project_brief
from app.analysis.question_specs import ensure_question_answer_spec, validate_answer_spec
from app.clarification_forms import OptionDefinition, QuestionCreate, QuestionType, ValidationConfig
from app.schemas import AnalysisResponse, ClarificationQuestion, RequirementStatus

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


class FormSuggestionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_type: Literal["project_ledger", "analysis_run"] = "project_ledger"
    analysis_run_id: str | None = None
    question_ids: list[str] | None = None
    blocking_only: bool = False
    max_questions: int = Field(default=8, ge=1, le=100)


class SuggestedFormQuestion(BaseModel):
    source_question_id: str
    question_text: str
    question_type: QuestionType
    description: str | None = None
    required: bool
    display_order: int
    options: list[OptionDefinition] = Field(default_factory=list)
    validation_config: ValidationConfig = Field(default_factory=ValidationConfig)
    priority: int
    blocking: bool
    ambiguity: str
    reason: str = ""
    provenance: QuestionProvenance
    warnings: list[str] = Field(default_factory=list)


class FormSuggestionsResponse(BaseModel):
    project_id: str
    source_type: Literal["project_ledger", "analysis_run"]
    analysis_run_id: str | None = None
    ledger_fingerprint: str
    proposed_brief_summary: str = ""
    suggestions: list[SuggestedFormQuestion] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GenerateFormRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_type: Literal["project_ledger", "analysis_run"] = "project_ledger"
    analysis_run_id: str | None = None
    question_ids: list[str] | None = None
    blocking_only: bool = False
    max_questions: int = Field(default=8, ge=1, le=100)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    brief_summary: str | None = Field(default=None, max_length=20000)
    expires_at: datetime | None = None
    max_submissions: int = Field(default=1, ge=1, le=100)
    expected_ledger_fingerprint: str | None = None

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("title cannot be blank")
        return stripped

    @field_validator("expires_at")
    @classmethod
    def expires_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("expires_at must include a timezone")
        return value


def _question_to_definition_parts(
    q: ClarificationQuestion,
) -> tuple[QuestionType, list[OptionDefinition], ValidationConfig]:
    spec = validate_answer_spec(q.answer_spec, q.question)
    qtype = QuestionType(spec.question_type)
    options = [OptionDefinition(id=opt.id, label=opt.label) for opt in spec.options]
    cfg_data = spec.validation_config.model_dump(exclude_none=True)
    return qtype, options, ValidationConfig.model_validate(cfg_data)


def build_form_suggestions(
    *,
    project_id: str,
    project_name: str,
    project_type: str,
    ledger_snapshot: list[dict] | None,
    request: FormSuggestionsRequest,
    analysis_response: AnalysisResponse | None = None,
) -> FormSuggestionsResponse:
    """Build validated, TOPSIS-ordered form question suggestions from Option B state."""
    records = [ProjectRequirementRecord.model_validate(item) for item in (ledger_snapshot or [])]
    current_fp = ledger_fingerprint(ledger_snapshot)
    warnings: list[str] = []

    if request.source_type == "project_ledger":
        outputs = project_outputs(project_id, project_name, project_type, ledger_snapshot or [])
        raw_questions = [ClarificationQuestion.model_validate(q) for q in outputs["questions"]]
        req_context = [r.requirement for r in records]
        proposed_summary = outputs["brief_markdown"]
    else:
        if analysis_response is None:
            raise ValueError("analysis_response is required for analysis_run source")
        raw_questions = [
            ensure_question_answer_spec(q, analysis_response.requirements)
            for q in analysis_response.questions
        ]
        req_context = analysis_response.requirements
        proposed_summary = render_project_brief(project_name, records) if records else analysis_response.brief_markdown

    # Exclude questions whose linked requirements are already confirmed/active
    active_confirmed_ids = {
        r.stable_id for r in records
        if r.lifecycle == "active" and r.requirement.status == RequirementStatus.CONFIRMED
    }
    by_id = {q.id: q for q in raw_questions}
    if request.question_ids is not None:
        missing = [qid for qid in request.question_ids if qid not in by_id]
        if missing:
            raise KeyError(f"Unknown question ID(s): {', '.join(missing)}")
        ordered = [by_id[qid] for qid in request.question_ids]
    else:
        ordered = raw_questions

    if request.blocking_only:
        ordered = [q for q in ordered if q.blocking]

    suggestions: list[SuggestedFormQuestion] = []
    for q in ordered:
        qtype, options, val_cfg = _question_to_definition_parts(q)
        prov = build_question_provenance(
            project_id=project_id,
            source_type=request.source_type,
            question=q,
            ledger_snapshot=ledger_snapshot,
            analysis_run_id=request.analysis_run_id,
            analysis_response=analysis_response,
            question_snapshot={
                "question_text": q.question,
                "question_type": qtype.value,
                "options": [opt.model_dump(mode="json") for opt in options],
                "validation_config": val_cfg.model_dump(mode="json", exclude_none=True),
            },
        )
        # Skip questions that only point to already-confirmed active requirements
        if request.question_ids is None and prov.stable_requirement_ids and all(
            sid in active_confirmed_ids for sid in prov.stable_requirement_ids
        ):
            continue
        suggestions.append(
            SuggestedFormQuestion(
                source_question_id=q.id,
                question_text=q.question,
                question_type=qtype,
                description=q.reason or None,
                required=bool(q.blocking),
                display_order=len(suggestions) + 1,
                options=options,
                validation_config=val_cfg,
                priority=q.priority,
                blocking=q.blocking,
                ambiguity=q.ambiguity,
                reason=q.reason,
                provenance=prov,
                warnings=prov.warnings,
            )
        )
        if len(suggestions) >= request.max_questions:
            break

    return FormSuggestionsResponse(
        project_id=project_id,
        source_type=request.source_type,
        analysis_run_id=request.analysis_run_id,
        ledger_fingerprint=current_fp,
        proposed_brief_summary=proposed_summary,
        suggestions=suggestions,
        warnings=warnings,
    )


def suggestions_to_question_creates(suggestions: list[SuggestedFormQuestion]) -> list[QuestionCreate]:
    """Convert validated suggestions into QuestionCreate payloads with server provenance."""
    creates: list[QuestionCreate] = []
    for index, item in enumerate(suggestions, 1):
        creates.append(
            QuestionCreate(
                question_text=item.question_text,
                question_type=item.question_type,
                description=item.description,
                required=item.required,
                display_order=index,
                options=item.options,
                validation_config=item.validation_config,
                source_metadata=attach_provenance({}, item.provenance),
            )
        )
    return creates
