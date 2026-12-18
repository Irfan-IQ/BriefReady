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


class ApplicationPolicyError(Exception):
    def __init__(self, status_code: int, message: str, code: str = "application_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.code = code


def compute_selection_fingerprint(question_ids: list[str]) -> str:
    canonical = json.dumps(sorted(dict.fromkeys(question_ids)), separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


def _utc_dt(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        from datetime import timezone
        return value.replace(tzinfo=timezone.utc)
    return value


def claim_submission_application(
    db: Any,
    *,
    submission_id: str,
    form_id: str,
    project_id: str,
    user_id: str,
    question_ids: list[str],
    idempotency_key: str,
    expected_ledger_fingerprint: str | None = None,
    lease_seconds: int = 120,
) -> tuple[Any, bool]:
    """Claim a durable application attempt under a short transaction.

    Returns `(application, is_replay)`. Raises `ApplicationPolicyError` on
    validation, review, idempotency, or concurrency conflicts.
    """
    from datetime import timedelta
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.models import (
        ClarificationForm,
        ClarificationFormApplication,
        ClarificationFormSubmission,
        Project,
        new_id,
        utc_now,
    )

    if not idempotency_key or not idempotency_key.strip():
        raise ApplicationPolicyError(422, "request_token is required", "invalid_request")
    if not question_ids:
        raise ApplicationPolicyError(422, "At least one question_id must be selected", "empty_selection")
    deduped_qids = list(dict.fromkeys(question_ids))

    sub = db.scalar(
        select(ClarificationFormSubmission)
        .options(selectinload(ClarificationFormSubmission.answers))
        .where(
            ClarificationFormSubmission.id == submission_id,
            ClarificationFormSubmission.form_id == form_id,
        )
        .with_for_update()
    )
    if sub is None:
        raise ApplicationPolicyError(404, "Submission not found", "not_found")
    if sub.review_status != "reviewed":
        raise ApplicationPolicyError(409, "Submission must be reviewed before applying answers", "submission_not_reviewed")

    form = db.scalar(
        select(ClarificationForm)
        .options(selectinload(ClarificationForm.questions))
        .where(ClarificationForm.id == form_id, ClarificationForm.project_id == project_id)
    )
    if form is None:
        raise ApplicationPolicyError(404, "Form not found", "not_found")
    project = db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user_id))
    if project is None:
        raise ApplicationPolicyError(404, "Project not found", "not_found")

    form_qids = {q.id for q in form.questions}
    answer_qids = {a.question_id for a in sub.answers}
    unknown = [qid for qid in deduped_qids if qid not in form_qids]
    if unknown:
        raise ApplicationPolicyError(422, f"Unknown or cross-form question IDs: {', '.join(unknown)}", "invalid_selection")
    unanswered = [qid for qid in deduped_qids if qid not in answer_qids]
    if unanswered:
        raise ApplicationPolicyError(422, f"Selected questions have no persisted answers: {', '.join(unanswered)}", "invalid_selection")

    sel_fp = compute_selection_fingerprint(deduped_qids)
    cur_ledger_fp = ledger_fingerprint(project.requirement_ledger)

    # 1. Check for an existing completed application on this submission
    completed = db.scalar(
        select(ClarificationFormApplication).where(
            ClarificationFormApplication.submission_id == submission_id,
            ClarificationFormApplication.status == "completed",
        )
    )
    if completed is not None:
        if completed.idempotency_key == idempotency_key:
            if completed.selection_fingerprint != sel_fp:
                raise ApplicationPolicyError(
                    409,
                    "Idempotency key was already used with a different answer selection",
                    "idempotency_conflict",
                )
            return completed, True
        raise ApplicationPolicyError(
            409,
            "Answers from this submission have already been applied",
            "already_applied",
        )

    if expected_ledger_fingerprint is not None and expected_ledger_fingerprint != cur_ledger_fp:
        raise ApplicationPolicyError(
            409,
            "Project requirements changed since preview; reload preview before applying.",
            "stale_project_state",
        )

    now = utc_now()
    existing = db.scalar(
        select(ClarificationFormApplication).where(
            ClarificationFormApplication.submission_id == submission_id,
            ClarificationFormApplication.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.selection_fingerprint != sel_fp:
            raise ApplicationPolicyError(
                409,
                "Idempotency key was already used with a different answer selection",
                "idempotency_conflict",
            )
        if existing.status == "processing":
            lease = _utc_dt(existing.lease_expires_at)
            if lease is not None and lease > now:
                raise ApplicationPolicyError(
                    409,
                    "This application request is already in progress",
                    "application_in_progress",
                )
        # Expired processing lease or failed attempt -> reclaim with new attempt_id
        existing.status = "processing"
        existing.attempt_id = new_id()
        existing.lease_expires_at = now + timedelta(seconds=lease_seconds)
        existing.ledger_baseline_fingerprint = cur_ledger_fp
        existing.failure_code = None
        existing.requested_by_user_id = user_id
        db.commit()
        db.refresh(existing)
        return existing, False

    # 2. Check if another key is actively processing this submission
    other_active = db.scalar(
        select(ClarificationFormApplication).where(
            ClarificationFormApplication.submission_id == submission_id,
            ClarificationFormApplication.status == "processing",
        )
    )
    if other_active is not None:
        lease = _utc_dt(other_active.lease_expires_at)
        if lease is not None and lease > now:
            raise ApplicationPolicyError(
                409,
                "Another application attempt is already in progress for this submission",
                "application_in_progress",
            )

    app_record = ClarificationFormApplication(
        submission_id=submission_id,
        form_id=form_id,
        project_id=project_id,
        requested_by_user_id=user_id,
        selected_question_ids=deduped_qids,
        status="processing",
        idempotency_key=idempotency_key,
        selection_fingerprint=sel_fp,
        ledger_baseline_fingerprint=cur_ledger_fp,
        attempt_id=new_id(),
        lease_expires_at=now + timedelta(seconds=lease_seconds),
    )
    db.add(app_record)
    db.commit()
    db.refresh(app_record)
    return app_record, False


def finalize_submission_application(
    db: Any,
    *,
    application_id: str,
    attempt_id: str,
    analysis_run_id: str,
    result_summary: dict[str, Any],
    evidence_manifest: dict[str, Any],
) -> Any:
    from sqlalchemy import select
    from app.models import ClarificationFormApplication, utc_now

    record = db.scalar(
        select(ClarificationFormApplication)
        .where(ClarificationFormApplication.id == application_id)
        .with_for_update()
    )
    if record is None or record.status != "processing" or record.attempt_id != attempt_id:
        raise ApplicationPolicyError(
            409,
            "Application attempt is no longer active; another attempt took ownership",
            "attempt_superseded",
        )
    record.status = "completed"
    record.resulting_analysis_run_id = analysis_run_id
    record.result_summary = result_summary
    record.evidence_manifest = evidence_manifest
    record.failure_code = None
    record.lease_expires_at = None
    record.completed_at = utc_now()
    return record


def fail_submission_application(
    db: Any,
    *,
    application_id: str,
    attempt_id: str,
    failure_code: str,
) -> None:
    from sqlalchemy import select
    from app.models import ClarificationFormApplication

    record = db.scalar(
        select(ClarificationFormApplication)
        .where(ClarificationFormApplication.id == application_id)
        .with_for_update()
    )
    if record is not None and record.status == "processing" and record.attempt_id == attempt_id:
        record.status = "failed"
        record.failure_code = failure_code
        record.lease_expires_at = None
        db.commit()


MAX_CLARIFICATION_ANSWERS = 25
MAX_CLARIFICATION_SOURCE_CHARS = 12000


class NormalizedClarificationAnswer(BaseModel):
    question_id: str
    answer_id: str
    form_id: str
    submission_id: str
    question_text: str
    question_type: str
    unit: str | None = None
    original_value: Any
    selected_option_ids: list[str] = Field(default_factory=list)
    selected_labels: list[str] = Field(default_factory=list)
    other_text: str | None = None
    meaningful: bool
    unresolved_reason: str | None = None
    rendered_response: str
    stable_requirement_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ClarificationManifestEntry(BaseModel):
    segment_id: str
    form_id: str
    submission_id: str
    answer_id: str
    question_id: str
    question_type: str
    stable_requirement_ids: list[str] = Field(default_factory=list)
    original_value: Any
    block_start: int
    block_end: int
    answer_start: int
    answer_end: int


class ClarificationSourceBundle(BaseModel):
    source_id: str
    source_format: Literal["clarification_structured_v1"] = "clarification_structured_v1"
    canonical_text: str
    segments: list[Any] = Field(default_factory=list)
    normalized_answers: list[NormalizedClarificationAnswer] = Field(default_factory=list)
    skipped_question_ids: list[str] = Field(default_factory=list)
    manifest: list[ClarificationManifestEntry] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def normalize_stored_answer(
    *,
    form_id: str,
    submission_id: str,
    question_id: str,
    question_text: str,
    question_type: str,
    options: list[dict[str, Any]] | None,
    validation_config: dict[str, Any] | None,
    source_metadata: dict[str, Any] | None,
    answer_id: str,
    answer_value: Any,
) -> NormalizedClarificationAnswer:
    """Normalize a persisted ClarificationFormAnswer against its immutable published question."""
    prov = get_question_provenance(source_metadata)
    stable_ids = list(prov.stable_requirement_ids) if prov else []
    unit = (validation_config or {}).get("unit")
    warnings: list[str] = []

    if answer_value is None:
        return NormalizedClarificationAnswer(
            question_id=question_id,
            answer_id=answer_id,
            form_id=form_id,
            submission_id=submission_id,
            question_text=question_text,
            question_type=question_type,
            unit=unit,
            original_value=answer_value,
            meaningful=False,
            unresolved_reason="omitted",
            rendered_response="",
            stable_requirement_ids=stable_ids,
        )

    if question_type in {QuestionType.SINGLE_CHOICE.value, QuestionType.MULTIPLE_CHOICE.value}:
        option_map = {str(opt.get("id")): str(opt.get("label")) for opt in (options or []) if isinstance(opt, dict)}
        selected_ids = list(answer_value.get("selected", [])) if isinstance(answer_value, dict) else []
        other_text = answer_value.get("other_text") if isinstance(answer_value, dict) else None
        if isinstance(other_text, str):
            other_text = other_text.strip() or None

        if not selected_ids or selected_ids == ["__unsure__"]:
            return NormalizedClarificationAnswer(
                question_id=question_id,
                answer_id=answer_id,
                form_id=form_id,
                submission_id=submission_id,
                question_text=question_text,
                question_type=question_type,
                unit=unit,
                original_value=answer_value,
                selected_option_ids=selected_ids,
                meaningful=False,
                unresolved_reason="unsure" if "__unsure__" in selected_ids else "empty",
                rendered_response="",
                stable_requirement_ids=stable_ids,
            )

        labels: list[str] = []
        parts: list[str] = []
        for sid in selected_ids:
            if sid == "__unsure__":
                warnings.append(f"Question {question_id} included unsure alongside concrete selections.")
                continue
            if sid == "__other__":
                if other_text:
                    labels.append(f"Other ({other_text})")
                    parts.append(f"Other ({other_text})")
                continue
            label = option_map.get(sid)
            if label is None:
                warnings.append(f"Unknown stored option identifier '{sid}' on question {question_id}.")
                continue
            labels.append(label)
            parts.append(label)

        if not parts:
            return NormalizedClarificationAnswer(
                question_id=question_id,
                answer_id=answer_id,
                form_id=form_id,
                submission_id=submission_id,
                question_text=question_text,
                question_type=question_type,
                unit=unit,
                original_value=answer_value,
                selected_option_ids=selected_ids,
                selected_labels=labels,
                other_text=other_text,
                meaningful=False,
                unresolved_reason="unknown_options",
                rendered_response="",
                stable_requirement_ids=stable_ids,
                warnings=warnings,
            )
        rendered = f"Client selected: {', '.join(parts)}."
        return NormalizedClarificationAnswer(
            question_id=question_id,
            answer_id=answer_id,
            form_id=form_id,
            submission_id=submission_id,
            question_text=question_text,
            question_type=question_type,
            unit=unit,
            original_value=answer_value,
            selected_option_ids=selected_ids,
            selected_labels=labels,
            other_text=other_text,
            meaningful=True,
            rendered_response=rendered,
            stable_requirement_ids=stable_ids,
            warnings=warnings,
        )

    if question_type == QuestionType.BOOLEAN.value:
        if not isinstance(answer_value, bool):
            return NormalizedClarificationAnswer(
                question_id=question_id,
                answer_id=answer_id,
                form_id=form_id,
                submission_id=submission_id,
                question_text=question_text,
                question_type=question_type,
                original_value=answer_value,
                meaningful=False,
                unresolved_reason="invalid_type",
                rendered_response="",
                stable_requirement_ids=stable_ids,
                warnings=[f"Expected boolean answer on question {question_id}."],
            )
        return NormalizedClarificationAnswer(
            question_id=question_id,
            answer_id=answer_id,
            form_id=form_id,
            submission_id=submission_id,
            question_text=question_text,
            question_type=question_type,
            original_value=answer_value,
            meaningful=True,
            rendered_response=f"Client answered: {'Yes' if answer_value else 'No'}.",
            stable_requirement_ids=stable_ids,
        )

    if question_type == QuestionType.NUMBER.value:
        if isinstance(answer_value, bool) or not isinstance(answer_value, (int, float)):
            return NormalizedClarificationAnswer(
                question_id=question_id,
                answer_id=answer_id,
                form_id=form_id,
                submission_id=submission_id,
                question_text=question_text,
                question_type=question_type,
                unit=unit,
                original_value=answer_value,
                meaningful=False,
                unresolved_reason="invalid_type",
                rendered_response="",
                stable_requirement_ids=stable_ids,
                warnings=[f"Expected numeric answer on question {question_id}."],
            )
        num_str = str(int(answer_value)) if isinstance(answer_value, float) and answer_value.is_integer() else str(answer_value)
        suffix = f" {unit}" if unit else ""
        return NormalizedClarificationAnswer(
            question_id=question_id,
            answer_id=answer_id,
            form_id=form_id,
            submission_id=submission_id,
            question_text=question_text,
            question_type=question_type,
            unit=unit,
            original_value=answer_value,
            meaningful=True,
            rendered_response=f"Client answered: {num_str}{suffix}.",
            stable_requirement_ids=stable_ids,
        )

    # short_text, long_text, date
    text_val = str(answer_value).strip()
    if not text_val:
        return NormalizedClarificationAnswer(
            question_id=question_id,
            answer_id=answer_id,
            form_id=form_id,
            submission_id=submission_id,
            question_text=question_text,
            question_type=question_type,
            original_value=answer_value,
            meaningful=False,
            unresolved_reason="empty",
            rendered_response="",
            stable_requirement_ids=stable_ids,
        )
    normalized_inline = " ".join(line.strip() for line in text_val.splitlines() if line.strip())
    return NormalizedClarificationAnswer(
        question_id=question_id,
        answer_id=answer_id,
        form_id=form_id,
        submission_id=submission_id,
        question_text=question_text,
        question_type=question_type,
        original_value=answer_value,
        meaningful=True,
        rendered_response=f"Client answered: {normalized_inline}",
        stable_requirement_ids=stable_ids,
    )


def build_clarification_source_bundle(
    *,
    application_id: str,
    form: Any,
    submission: Any,
    selected_question_ids: list[str],
) -> ClarificationSourceBundle:
    """Build a deterministic canonical clarification source, manifest, and answer-aware segments."""
    from app.analysis.segments import SourceSegment

    if len(selected_question_ids) > MAX_CLARIFICATION_ANSWERS:
        raise ApplicationPolicyError(
            422,
            f"Too many answers selected ({len(selected_question_ids)}); maximum is {MAX_CLARIFICATION_ANSWERS}.",
            "selection_too_large",
        )

    selected_set = set(selected_question_ids)
    answers_by_qid = {a.question_id: a for a in submission.answers}
    ordered_questions = [q for q in sorted(form.questions, key=lambda x: x.display_order) if q.id in selected_set]

    normalized_list: list[NormalizedClarificationAnswer] = []
    skipped: list[str] = []
    all_warnings: list[str] = []

    for q in ordered_questions:
        ans = answers_by_qid.get(q.id)
        if ans is None:
            skipped.append(q.id)
            continue
        norm = normalize_stored_answer(
            form_id=form.id,
            submission_id=submission.id,
            question_id=q.id,
            question_text=q.question_text,
            question_type=q.question_type,
            options=q.options or [],
            validation_config=q.validation_config or {},
            source_metadata=q.source_metadata or {},
            answer_id=ans.id,
            answer_value=ans.answer_value,
        )
        normalized_list.append(norm)
        all_warnings.extend(norm.warnings)
        if not norm.meaningful:
            skipped.append(q.id)

    meaningful_items = [item for item in normalized_list if item.meaningful]
    if not meaningful_items:
        raise ApplicationPolicyError(
            422,
            "Selected answers contain no meaningful resolved responses (only omitted or unsure values).",
            "no_meaningful_answers",
        )

    source_id = f"clarification:{application_id}"
    chunks: list[str] = []
    segments: list[SourceSegment] = []
    manifest: list[ClarificationManifestEntry] = []
    cursor = 0

    for idx, item in enumerate(meaningful_items, 1):
        if idx > 1:
            chunks.append("\n\n")
            cursor += 2
        q_line = f"Question: {' '.join(item.question_text.split())}"
        a_line = item.rendered_response
        block = f"{q_line}\n{a_line}"
        block_start = cursor
        block_end = block_start + len(block)
        answer_start = block_start + len(q_line) + 1
        answer_end = block_end
        chunks.append(block)
        cursor = block_end

        seg_id = f"c{idx}"
        segments.append(
            SourceSegment(
                source_id=source_id,
                id=seg_id,
                text=block,
                normalized_text=block,
                start=block_start,
                end=block_end,
                order=idx - 1,
                origin={
                    "kind": "clarification_answer",
                    "question_id": item.question_id,
                    "answer_id": item.answer_id,
                    "question_type": item.question_type,
                    "stable_requirement_ids": ",".join(item.stable_requirement_ids),
                },
            )
        )
        manifest.append(
            ClarificationManifestEntry(
                segment_id=seg_id,
                form_id=item.form_id,
                submission_id=item.submission_id,
                answer_id=item.answer_id,
                question_id=item.question_id,
                question_type=item.question_type,
                stable_requirement_ids=item.stable_requirement_ids,
                original_value=item.original_value,
                block_start=block_start,
                block_end=block_end,
                answer_start=answer_start,
                answer_end=answer_end,
            )
        )

    canonical_text = "".join(chunks)
    if len(canonical_text) > MAX_CLARIFICATION_SOURCE_CHARS:
        raise ApplicationPolicyError(
            422,
            f"Selected answers exceed the maximum processing size ({len(canonical_text)} > {MAX_CLARIFICATION_SOURCE_CHARS} chars). Select fewer answers.",
            "source_too_large",
        )

    return ClarificationSourceBundle(
        source_id=source_id,
        canonical_text=canonical_text,
        segments=segments,
        normalized_answers=normalized_list,
        skipped_question_ids=skipped,
        manifest=manifest,
        warnings=list(dict.fromkeys(all_warnings)),
    )


class ClarificationReconciliationOutcome(BaseModel):
    updated_ledger: list[dict[str, Any]]
    requirements_resolved: list[str] = Field(default_factory=list)
    requirements_remaining_unresolved: list[str] = Field(default_factory=list)
    new_requirements: list[str] = Field(default_factory=list)
    requirements_needing_review: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    remap: dict[str, str] = Field(default_factory=dict)


def _match_manifest_entry(
    req: Any,
    manifest: list[ClarificationManifestEntry],
) -> list[str]:
    """Find stable_requirement_ids associated with this requirement via its cited segment or evidence."""
    by_seg = {entry.segment_id: entry for entry in manifest}
    for eid in getattr(req, "evidence_ids", []) or []:
        if eid in by_seg:
            return list(by_seg[eid].stable_requirement_ids)
    for ev in getattr(req, "evidence", []) or []:
        for entry in manifest:
            if ev.start >= entry.block_start and ev.end <= entry.block_end:
                return list(entry.stable_requirement_ids)
    return []


async def reconcile_clarification_into_ledger(
    *,
    existing_ledger: list[dict[str, Any]],
    response: AnalysisResponse,
    manifest: list[ClarificationManifestEntry],
    embedder: Any = None,
    nli: Any = None,
    deadline: float = 4.0,
) -> ClarificationReconciliationOutcome:
    """Reconcile clarification-derived requirements into Project.requirement_ledger conservatively."""
    from app.analysis.project_ledger import _event, update_project_ledger
    from app.analysis.scope import clarification_accepted
    from app.schemas import RequirementStatus as ReqStatus

    records = [ProjectRequirementRecord.model_validate(item) for item in existing_ledger]
    by_id = {r.stable_id: r for r in records}
    resolved: list[str] = []
    new_reqs: list[str] = []
    warnings: list[str] = []
    remap: dict[str, str] = {}
    unmatched_reqs = []

    for req in response.requirements:
        is_verified = clarification_accepted(req)
        target_ids = _match_manifest_entry(req, manifest)
        # Pick the best matching linked record (exact category match first for compound questions)
        candidates = [by_id[sid] for sid in target_ids if sid in by_id]
        unresolved_candidates = [
            c for c in candidates
            if c.lifecycle in {"review", "active"} and c.requirement.status != ReqStatus.CONFIRMED
        ]
        target = next((c for c in unresolved_candidates if c.requirement.category == req.category), None)
        if target is None and unresolved_candidates:
            target = unresolved_candidates[0]

        if target is not None:
            if is_verified:
                updated_req = req.model_copy(update={"stable_id": target.stable_id, "change_type": "clarified"})
                target.requirement = updated_req
                target.lifecycle = "active"
                target.review_reason = ""
                target.history.append(_event(updated_req, response.analysis_id, "resolved_by_clarification"))
                resolved.append(target.stable_id)
                remap[req.id] = target.stable_id
            else:
                ver_state = (req.verification or {}).get("state", "pending")
                target.lifecycle = "review"
                target.review_reason = f"Clarification interpretation is {ver_state}; owner review required."
                target.history.append(_event(req, response.analysis_id, "clarification_needs_review"))
                warnings.append(f"Requirement {target.stable_id} remains in review ({ver_state}).")
                remap[req.id] = target.stable_id
            continue

        # Check if linked to an already-confirmed active requirement (possible conflict / negation)
        confirmed_target = next(
            (c for c in candidates if c.lifecycle == "active" and c.requirement.status == ReqStatus.CONFIRMED),
            None,
        )
        if confirmed_target is not None:
            negation_or_diff = (
                req.polarity == "negative"
                or req.modality == "prohibited"
                or req.statement.casefold().strip(" .") != confirmed_target.requirement.statement.casefold().strip(" .")
            )
            if negation_or_diff:
                stable = req.stable_id or req.id
                review_rec = ProjectRequirementRecord(
                    stable_id=stable,
                    requirement=req.model_copy(update={"stable_id": stable}),
                    lifecycle="review",
                    review_reason="Client clarification may conflict with earlier confirmed requirement; owner review required.",
                    conflicts_with=[confirmed_target.stable_id],
                    history=[_event(req, response.analysis_id, "clarification_conflict")],
                )
                records.append(review_rec)
                by_id[stable] = review_rec
                warnings.append(f"Clarification for {confirmed_target.stable_id} may conflict with existing scope and needs review.")
                remap[req.id] = stable
                continue

        unmatched_reqs.append(req)

    serialized = [r.model_dump(mode="json") for r in records]
    if unmatched_reqs:
        sub_response = response.model_copy(update={"requirements": unmatched_reqs})
        serialized, sub_warnings, sub_remap = await update_project_ledger(
            serialized, sub_response, embedder=embedder, nli=nli, deadline=deadline
        )
        warnings.extend(sub_warnings)
        remap.update(sub_remap)
        # Enforce strict verification gate on any newly added clarification-derived records
        post_records = [ProjectRequirementRecord.model_validate(item) for item in serialized]
        by_post = {r.stable_id: r for r in post_records}
        existing_ids = set(by_id.keys())
        for req in unmatched_reqs:
            sid = sub_remap.get(req.id, req.stable_id or req.id)
            rec = by_post.get(sid)
            if rec is not None and sid not in existing_ids:
                new_reqs.append(sid)
                if not clarification_accepted(req) and rec.lifecycle == "active":
                    rec.lifecycle = "review"
                    rec.review_reason = "Clarification-derived requirement requires explicit verification."
                    warnings.append(f"New requirement {sid} requires verification review.")
        serialized = [r.model_dump(mode="json") for r in post_records]

    final_records = [ProjectRequirementRecord.model_validate(item) for item in serialized]
    needing_review = [r.stable_id for r in final_records if r.lifecycle == "review"]
    remaining_unresolved = [
        r.stable_id for r in final_records
        if r.lifecycle in {"review", "active"} and r.requirement.status != ReqStatus.CONFIRMED
    ]
    return ClarificationReconciliationOutcome(
        updated_ledger=serialized,
        requirements_resolved=list(dict.fromkeys(resolved)),
        requirements_remaining_unresolved=list(dict.fromkeys(remaining_unresolved)),
        new_requirements=list(dict.fromkeys(new_reqs)),
        requirements_needing_review=list(dict.fromkeys(needing_review)),
        warnings=list(dict.fromkeys(warnings)),
        remap=remap,
    )


async def apply_clarification_submission(
    db: Any,
    *,
    form_id: str,
    submission_id: str,
    project_id: str,
    user_id: str,
    question_ids: list[str],
    idempotency_key: str,
    expected_ledger_fingerprint: str | None,
    chat_id: str | None,
    provider: Any,
) -> dict[str, Any]:
    """Execute the full Option B clarification application workflow with durable tracking."""
    import asyncio
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.analysis.context import build_knowledge_from_ledger, knowledge_context
    from app.analysis.gemini_manager import GeminiServiceUnavailable
    from app.analysis.identity import assign_stable_ids
    from app.analysis.pipeline import analyze
    from app.analysis.project_ledger import project_outputs
    from app.analysis.semantic_runtime import get_semantic_models
    from app.config import get_settings
    from app.models import (
        AnalysisRun,
        BriefVersion,
        Chat,
        ClarificationForm,
        ClarificationFormSubmission,
        Message,
        Project,
        utc_now,
    )
    from app.schemas import ClientInput

    # 1. Claim durable application attempt in a short transaction
    app_record, is_replay = claim_submission_application(
        db,
        submission_id=submission_id,
        form_id=form_id,
        project_id=project_id,
        user_id=user_id,
        question_ids=question_ids,
        idempotency_key=idempotency_key,
        expected_ledger_fingerprint=expected_ledger_fingerprint,
    )

    project = db.get(Project, project_id)
    if project is None:
        raise ApplicationPolicyError(404, "Project not found", "not_found")

    if is_replay:
        outputs = project_outputs(project.id, project.name, project.project_type, project.requirement_ledger or [])
        return {
            "application_id": app_record.id,
            "status": app_record.status,
            "analysis_run_id": app_record.resulting_analysis_run_id,
            "replayed": True,
            **app_record.result_summary,
            "project_outputs": outputs,
        }

    # 2. Load immutable form/submission data and build canonical source
    form = db.scalar(
        select(ClarificationForm)
        .options(selectinload(ClarificationForm.questions))
        .where(ClarificationForm.id == form_id, ClarificationForm.project_id == project_id)
    )
    sub = db.scalar(
        select(ClarificationFormSubmission)
        .options(selectinload(ClarificationFormSubmission.answers))
        .where(ClarificationFormSubmission.id == submission_id, ClarificationFormSubmission.form_id == form_id)
    )
    if form is None or sub is None:
        fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code="not_found")
        raise ApplicationPolicyError(404, "Form or submission not found", "not_found")

    if chat_id is not None:
        chat_obj = db.scalar(select(Chat).where(Chat.id == chat_id, Chat.project_id == project_id))
        if chat_obj is None:
            fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code="invalid_chat")
            raise ApplicationPolicyError(404, "Chat not found in project", "invalid_chat")

    try:
        bundle = build_clarification_source_bundle(
            application_id=app_record.id,
            form=form,
            submission=sub,
            selected_question_ids=app_record.selected_question_ids,
        )
    except ApplicationPolicyError as exc:
        fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code=exc.code)
        raise

    # 3. Prepare bounded project context and release DB transaction before inference
    context_dict = {
        "shared_context": project.shared_context if project.shared_context_reviewed else "",
        "client_name": project.client_name,
        "project_type": project.project_type,
        "deadline": project.deadline.isoformat() if project.deadline else None,
        "clarification_form_title": form.title,
    }
    context = json.dumps(context_dict)
    if project.requirement_ledger:
        knowledge = build_knowledge_from_ledger(
            project.requirement_ledger,
            project.shared_context,
            "",
            project.shared_context_reviewed,
        )
        context += "\nPrior project knowledge:\n" + knowledge_context(knowledge)

    previous_runs = [
        AnalysisResponse.model_validate(run.response_json)
        for run in db.scalars(
            select(AnalysisRun)
            .join(Chat, Chat.id == AnalysisRun.chat_id)
            .where(Chat.project_id == project_id)
            .order_by(AnalysisRun.created_at)
        )
    ]
    db.rollback()

    # 4. Run Option B analyze() with answer-aware segments
    client_input = ClientInput(
        text=bundle.canonical_text,
        source_id=bundle.source_id,
        project_type=project.project_type if project.project_type in {"software", "hardware", "other", "unknown"} else "unknown",
    )
    try:
        response = await analyze(
            client_input,
            provider,
            context,
            source_segments=bundle.segments,
        )
    except TimeoutError as exc:
        fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code="provider_timeout")
        raise ApplicationPolicyError(504, "Analysis provider timed out", "provider_timeout") from exc
    except GeminiServiceUnavailable as exc:
        is_timeout = "deadline" in str(exc).casefold() or "timed out" in str(exc).casefold()
        code = "provider_timeout" if is_timeout else "provider_unavailable"
        status_code = 504 if is_timeout else 503
        fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code=code)
        raise ApplicationPolicyError(status_code, str(exc), code) from exc
    except Exception as exc:
        fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code="analysis_failed")
        raise ApplicationPolicyError(500, f"Clarification analysis failed: {type(exc).__name__}", "analysis_failed") from exc

    response = assign_stable_ids(response, previous_runs, project_id)

    # 5. Reacquire Project row lock and verify project state has not changed during inference
    locked_project = db.scalar(
        select(Project).where(Project.id == project_id, Project.user_id == user_id).with_for_update()
    )
    if locked_project is None:
        fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code="not_found")
        raise ApplicationPolicyError(404, "Project not found", "not_found")
    db.refresh(locked_project)
    if ledger_fingerprint(locked_project.requirement_ledger) != app_record.ledger_baseline_fingerprint:
        fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code="stale_project_state")
        raise ApplicationPolicyError(
            409,
            "Project requirement ledger changed during processing; reload preview and retry.",
            "stale_project_state",
        )

    # 6. Targeted clarification reconciliation
    settings = get_settings()
    embedder, nli = get_semantic_models(settings)
    try:
        outcome = await asyncio.wait_for(
            reconcile_clarification_into_ledger(
                existing_ledger=locked_project.requirement_ledger or [],
                response=response,
                manifest=bundle.manifest,
                embedder=embedder,
                nli=nli,
                deadline=min(4.0, settings.semantic_deadline_seconds),
            ),
            5.0,
        )
    except Exception:
        outcome = await reconcile_clarification_into_ledger(
            existing_ledger=locked_project.requirement_ledger or [],
            response=response,
            manifest=bundle.manifest,
        )
        outcome.warnings.append("Project semantic reconciliation was unavailable; conservative review applied.")

    updated_reqs = [
        req.model_copy(update={"stable_id": outcome.remap.get(req.id, req.stable_id)})
        for req in response.requirements
    ]
    final_response = response.model_copy(
        update={
            "requirements": updated_reqs,
            "warnings": list(dict.fromkeys([*response.warnings, *bundle.warnings, *outcome.warnings])),
        }
    )

    # 7. Select or create clarification chat and persist Message, AnalysisRun, BriefVersion, Ledger, and Application atomically
    try:
        if chat_id is not None:
            target_chat = db.scalar(select(Chat).where(Chat.id == chat_id, Chat.project_id == project_id))
        else:
            target_chat = db.scalar(
                select(Chat)
                .where(Chat.project_id == project_id, Chat.title == "Client clarifications")
                .order_by(Chat.created_at.desc())
            )
            if target_chat is None:
                target_chat = Chat(project_id=project_id, user_id=user_id, title="Client clarifications")
                db.add(target_chat)
                db.flush()

        msg = Message(chat_id=target_chat.id, role="client", content=bundle.canonical_text)
        db.add(msg)
        db.flush()

        run = AnalysisRun(
            id=final_response.analysis_id,
            chat_id=target_chat.id,
            source_message_id=msg.id,
            input_json=client_input.model_dump(mode="json"),
            response_json=final_response.model_dump(mode="json"),
        )
        db.add(run)
        db.flush()
        db.add(BriefVersion(analysis_run_id=run.id, version=1, content=final_response.brief_markdown))
        target_chat.updated_at = utc_now()

        from app.version_tracking.capture import capture_if_meaningful

        capture_if_meaningful(db, locked_project, user_id, trigger="baseline",
                              operation_id=f"clarification:{app_record.id}:before")
        locked_project.requirement_ledger = outcome.updated_ledger

        applied_qids = [entry.question_id for entry in bundle.manifest]
        result_summary = {
            "applied_question_ids": applied_qids,
            "skipped_question_ids": bundle.skipped_question_ids,
            "requirements_resolved": outcome.requirements_resolved,
            "requirements_remaining_unresolved": outcome.requirements_remaining_unresolved,
            "new_requirements": outcome.new_requirements,
            "requirements_needing_review": outcome.requirements_needing_review,
            "warnings": list(dict.fromkeys([*bundle.warnings, *outcome.warnings])),
        }
        manifest_payload = {
            "source_id": bundle.source_id,
            "source_format": bundle.source_format,
            "entries": [e.model_dump(mode="json") for e in bundle.manifest],
        }
        finalize_submission_application(
            db,
            application_id=app_record.id,
            attempt_id=app_record.attempt_id,
            analysis_run_id=run.id,
            result_summary=result_summary,
            evidence_manifest=manifest_payload,
        )
        capture_if_meaningful(db, locked_project, user_id, trigger="clarification_application",
                              operation_id=app_record.id,
                              source_metadata={"application_id": app_record.id, "analysis_run_id": run.id})
        db.commit()
    except ApplicationPolicyError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        fail_submission_application(db, application_id=app_record.id, attempt_id=app_record.attempt_id, failure_code="finalization_failed")
        raise ApplicationPolicyError(500, f"Failed to finalize clarification application: {type(exc).__name__}", "finalization_failed") from exc

    outputs = project_outputs(
        locked_project.id,
        locked_project.name,
        locked_project.project_type,
        locked_project.requirement_ledger or [],
    )
    return {
        "application_id": app_record.id,
        "status": "completed",
        "analysis_run_id": run.id,
        "replayed": False,
        **result_summary,
        "project_outputs": outputs,
    }


class ApplyPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_ids: list[str] | None = Field(default=None, max_length=MAX_CLARIFICATION_ANSWERS)


class ApplyPreviewItem(BaseModel):
    question_id: str
    question_text: str
    question_type: str
    rendered_response: str
    meaningful: bool
    unresolved_reason: str | None = None
    stable_requirement_ids: list[str] = Field(default_factory=list)
    requirement_states: list[dict[str, Any]] = Field(default_factory=list)
    linkage_status: str = "unlinked"
    warnings: list[str] = Field(default_factory=list)


class ApplyPreviewResponse(BaseModel):
    form_id: str
    submission_id: str
    project_id: str
    review_status: str
    eligible: bool
    eligibility_reasons: list[str] = Field(default_factory=list)
    ledger_fingerprint: str
    items: list[ApplyPreviewItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ApplySubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_ids: list[str] = Field(min_length=1, max_length=MAX_CLARIFICATION_ANSWERS)
    request_token: str = Field(min_length=1, max_length=128)
    expected_ledger_fingerprint: str | None = None
    chat_id: str | None = None


class ApplySubmissionResponse(BaseModel):
    application_id: str
    status: str
    analysis_run_id: str | None = None
    replayed: bool = False
    applied_question_ids: list[str] = Field(default_factory=list)
    skipped_question_ids: list[str] = Field(default_factory=list)
    requirements_resolved: list[str] = Field(default_factory=list)
    requirements_remaining_unresolved: list[str] = Field(default_factory=list)
    new_requirements: list[str] = Field(default_factory=list)
    requirements_needing_review: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    project_outputs: dict[str, Any] = Field(default_factory=dict)


class ApplicationStatusResponse(BaseModel):
    application_id: str
    submission_id: str
    form_id: str
    project_id: str
    status: str
    selected_question_ids: list[str] = Field(default_factory=list)
    resulting_analysis_run_id: str | None = None
    result_summary: dict[str, Any] = Field(default_factory=dict)
    failure_code: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


def build_apply_preview(
    *,
    form: Any,
    submission: Any,
    project: Any,
    question_ids: list[str] | None,
) -> ApplyPreviewResponse:
    """Build a deterministic, non-mutating preview of selected persisted answers."""
    records = [ProjectRequirementRecord.model_validate(item) for item in (project.requirement_ledger or [])]
    by_id = {r.stable_id: r for r in records}
    cur_fp = ledger_fingerprint(project.requirement_ledger)

    answers_by_qid = {a.question_id: a for a in submission.answers}
    form_qids = {q.id for q in form.questions}
    if question_ids is not None:
        unknown = [qid for qid in question_ids if qid not in form_qids]
        if unknown:
            raise ApplicationPolicyError(422, f"Unknown or cross-form question IDs: {', '.join(unknown)}", "invalid_selection")
        selected_set = set(question_ids)
    else:
        selected_set = set(answers_by_qid.keys())

    items: list[ApplyPreviewItem] = []
    all_warnings: list[str] = []
    for q in sorted(form.questions, key=lambda x: x.display_order):
        if q.id not in selected_set:
            continue
        ans = answers_by_qid.get(q.id)
        if ans is None:
            items.append(
                ApplyPreviewItem(
                    question_id=q.id,
                    question_text=q.question_text,
                    question_type=q.question_type,
                    rendered_response="",
                    meaningful=False,
                    unresolved_reason="unanswered",
                    warnings=["No persisted answer for this question."],
                )
            )
            continue
        norm = normalize_stored_answer(
            form_id=form.id,
            submission_id=submission.id,
            question_id=q.id,
            question_text=q.question_text,
            question_type=q.question_type,
            options=q.options or [],
            validation_config=q.validation_config or {},
            source_metadata=q.source_metadata or {},
            answer_id=ans.id,
            answer_value=ans.answer_value,
        )
        prov = get_question_provenance(q.source_metadata)
        linkage_status = prov.linkage_status if prov else "unlinked"
        item_warnings = list(norm.warnings)
        if prov is not None:
            fresh, prov_warnings = check_provenance_freshness(prov, project.requirement_ledger)
            if not fresh:
                item_warnings.extend(prov_warnings)
        req_states = []
        for sid in norm.stable_requirement_ids:
            rec = by_id.get(sid)
            if rec is not None:
                req_states.append({
                    "stable_id": rec.stable_id,
                    "statement": rec.requirement.statement,
                    "status": rec.requirement.status.value,
                    "lifecycle": rec.lifecycle,
                })
        all_warnings.extend(item_warnings)
        items.append(
            ApplyPreviewItem(
                question_id=q.id,
                question_text=q.question_text,
                question_type=q.question_type,
                rendered_response=norm.rendered_response,
                meaningful=norm.meaningful,
                unresolved_reason=norm.unresolved_reason,
                stable_requirement_ids=norm.stable_requirement_ids,
                requirement_states=req_states,
                linkage_status=linkage_status,
                warnings=list(dict.fromkeys(item_warnings)),
            )
        )

    reasons: list[str] = []
    if submission.review_status != "reviewed":
        reasons.append("Submission must be marked 'reviewed' before applying.")
    if not any(item.meaningful for item in items):
        reasons.append("Selection contains no meaningful resolved answers.")

    return ApplyPreviewResponse(
        form_id=form.id,
        submission_id=submission.id,
        project_id=project.id,
        review_status=submission.review_status,
        eligible=len(reasons) == 0,
        eligibility_reasons=reasons,
        ledger_fingerprint=cur_fp,
        items=items,
        warnings=list(dict.fromkeys(all_warnings)),
    )
