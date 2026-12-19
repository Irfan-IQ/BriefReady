"""Persistent, pipeline-independent client clarification forms."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.analysis.gemini_provider import GeminiProvider
from app.auth import current_user_required
from app.clarification_forms import (
    DeveloperSubmissionResponse, FormCreate, FormResponse, FormStatus, FormUpdate, FormSummary,
    OrderUpdate, PublishResponse, PublicFormResponse, PublicQuestionResponse, QuestionCreate, QuestionDefinition, QuestionResponse,
    QuestionUpdate, ReviewUpdate, SubmissionRequest, SubmissionResponse, validate_answer,
)
from app.clarification_form_integration import (
    ApplicationPolicyError,
    ApplicationStatusResponse,
    ApplyPreviewRequest,
    ApplyPreviewResponse,
    ApplySubmissionRequest,
    ApplySubmissionResponse,
    FormSuggestionsRequest,
    FormSuggestionsResponse,
    GenerateFormRequest,
    apply_clarification_submission,
    attach_provenance,
    build_apply_preview,
    build_form_suggestions,
    check_provenance_freshness,
    get_question_provenance,
    ledger_fingerprint,
    mark_provenance_on_edit,
    sanitize_provenance_for_duplicate,
    strip_untrusted_provenance,
    suggestions_to_question_creates,
)
from app.db import get_db
from app.dependencies import get_analysis_provider
from app.rate_limit import clarification_limiter
from app.config import get_settings
from app.models import AnalysisRun, Chat, ClarificationForm, ClarificationFormAnswer, ClarificationFormApplication, ClarificationFormQuestion, ClarificationFormSubmission, Project, User, new_id, utc_now
from app.routes.platform import _gmail_project_allowed
from app.schemas import AnalysisResponse

router = APIRouter(prefix="/api/v1/clarification-form", tags=["clarification-form"])


def _check_public_limit(request: Request, kind: str) -> None:
    identity = request.client.host if request.client else "unknown"
    if not clarification_limiter(kind).check_and_consume(f"{identity}:{kind}"):
        raise HTTPException(429, "Too many requests. Please try again later.")


def _share_url(token: str) -> str | None:
    base = get_settings().clarification_frontend_url
    return f"{base.rstrip('/')}/clarification/{token}" if base else None


def _canonical_submission(answers: dict, name: str | None, email: str | None) -> str:
    return json.dumps({"answers": answers, "respondent_name": name, "respondent_email": email}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

def _utc_datetime(value: datetime) -> datetime:
    """Treat legacy naive database timestamps as UTC before comparing them."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)

def _private_form(db: Session, form_id: str, user_id: str) -> ClarificationForm:
    # A form belongs to the user when it was created by them; project-scoped
    # forms additionally remain accessible to the project owner.
    form = db.scalar(
        select(ClarificationForm)
        .outerjoin(Project, Project.id == ClarificationForm.project_id)
        .options(selectinload(ClarificationForm.questions))
        .where(
            ClarificationForm.id == form_id,
            (ClarificationForm.created_by_user_id == user_id) | (Project.user_id == user_id),
        )
        .with_for_update()
    )
    if form is None:
        raise HTTPException(404, "Form not found")
    return form

def _public_form(db: Session, token: str, *, lock: bool = False) -> ClarificationForm:
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", token):
        raise HTTPException(404, "Form not found or expired")
    query = select(ClarificationForm).options(selectinload(ClarificationForm.questions)).where(ClarificationForm.public_token_digest == _digest(token))
    if lock:
        query = query.with_for_update()
    form = db.scalar(query)
    now = utc_now()
    if form is None or form.status != FormStatus.PUBLISHED or form.revoked_at or form.closed_at or (form.expires_at and _utc_datetime(form.expires_at) <= now):
        raise HTTPException(404, "Form not found or expired")
    return form

def _q(q: ClarificationFormQuestion) -> QuestionResponse:
    return QuestionResponse(id=q.id, question_text=q.question_text, question_type=q.question_type, description=q.description, required=q.required, display_order=q.display_order, options=q.options or [], validation_config=q.validation_config or {}, source_metadata=q.source_metadata or {}, created_at=q.created_at, updated_at=q.updated_at)

def _form(form: ClarificationForm) -> FormResponse:
    return FormResponse(id=form.id, project_id=form.project_id, chat_id=form.chat_id, title=form.title, description=form.description, brief_summary=form.brief_summary, status=form.status, expires_at=form.expires_at, published_at=form.published_at, closed_at=form.closed_at, revoked_at=form.revoked_at, created_at=form.created_at, updated_at=form.updated_at, max_submissions=form.max_submissions, questions=[_q(q) for q in sorted(form.questions, key=lambda x: x.display_order)])

def _public(form: ClarificationForm) -> PublicFormResponse:
    questions = [PublicQuestionResponse(id=q.id, question_text=q.question_text, description=q.description, question_type=q.question_type, required=q.required, display_order=q.display_order, options=q.options or [], validation_config=q.validation_config or {}) for q in sorted(form.questions, key=lambda x: x.display_order)]
    return PublicFormResponse(id=form.id, title=form.title, description=form.description, brief_summary=form.brief_summary, expires_at=form.expires_at, questions=questions)

def _stored(payload: QuestionDefinition, form_id: str) -> ClarificationFormQuestion:
    return ClarificationFormQuestion(id=new_id(), form_id=form_id, question_text=payload.question_text, question_type=payload.question_type.value, description=payload.description, display_order=payload.display_order, required=payload.required, options=[x.model_dump(mode="json") for x in payload.options], validation_config=payload.validation_config.model_dump(mode="json", exclude_none=True), source_metadata=payload.source_metadata or {})

def _draft(form: ClarificationForm) -> None:
    if form.status != FormStatus.DRAFT:
        raise HTTPException(409, "Published forms cannot be edited")

def _authorized_project(db: Session, project_id: str, user_id: str, request: Request | None = None) -> Project:
    if request is not None and not _gmail_project_allowed(db, project_id, request):
        raise HTTPException(404, "Project not found")
    project = db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user_id))
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def _load_project_run(db: Session, project_id: str, run_id: str) -> AnalysisResponse:
    run = db.scalar(
        select(AnalysisRun)
        .join(Chat, Chat.id == AnalysisRun.chat_id)
        .where(AnalysisRun.id == run_id, Chat.project_id == project_id)
    )
    if run is None:
        raise HTTPException(404, "Analysis run not found")
    return AnalysisResponse.model_validate(run.response_json)


def _create_draft_form(
    db: Session,
    *,
    project_id: str | None,
    user_id: str,
    title: str,
    description: str,
    brief_summary: str,
    expires_at: datetime | None,
    max_submissions: int,
    source_metadata: dict,
    questions: list[QuestionDefinition],
    chat_id: str | None = None,
) -> ClarificationForm:
    form = ClarificationForm(
        project_id=project_id,
        chat_id=chat_id,
        created_by_user_id=user_id,
        title=title,
        description=description,
        brief_summary=brief_summary,
        expires_at=expires_at,
        max_submissions=max_submissions,
        source_metadata=source_metadata,
    )
    db.add(form)
    db.flush()
    form.questions = [_stored(q, form.id) for q in questions]
    return form


def _require_standalone_chat(db: Session, chat_id: str, user_id: str) -> Chat:
    """Resolve a project-less chat that belongs to the current user."""
    chat = db.scalar(select(Chat).where(Chat.id == chat_id, Chat.project_id.is_(None)))
    if chat is None:
        raise HTTPException(404, "Chat not found")
    if chat.user_id is not None and chat.user_id != user_id:
        raise HTTPException(404, "Chat not found")
    return chat


def _standalone_analysis_response(db: Session, chat_id: str, run_id: str) -> AnalysisResponse:
    run = db.scalar(
        select(AnalysisRun)
        .join(Chat, Chat.id == AnalysisRun.chat_id)
        .where(AnalysisRun.id == run_id, Chat.id == chat_id, Chat.project_id.is_(None))
    )
    if run is None:
        raise HTTPException(404, "Analysis run not found")
    return AnalysisResponse.model_validate(run.response_json)


@router.post("", response_model=FormResponse, status_code=201)
def create_form(payload: FormCreate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    if payload.project_id is not None:
        project = _authorized_project(db, payload.project_id, current_user.id)
        project_id: str | None = project.id
        chat_id: str | None = None
    else:
        assert payload.chat_id is not None
        chat = _require_standalone_chat(db, payload.chat_id, current_user.id)
        project_id = None
        chat_id = chat.id
    if len({q.display_order for q in payload.questions}) != len(payload.questions):
        raise HTTPException(422, "Question display_order values must be unique")
    cleaned_questions = [q.model_copy(update={"source_metadata": strip_untrusted_provenance(q.source_metadata)}) for q in payload.questions]
    form = _create_draft_form(
        db,
        project_id=project_id,
        chat_id=chat_id,
        user_id=current_user.id,
        title=payload.title,
        description=payload.description,
        brief_summary=payload.brief_summary,
        expires_at=payload.expires_at,
        max_submissions=payload.max_submissions,
        source_metadata=strip_untrusted_provenance(payload.source_metadata),
        questions=cleaned_questions,
    )
    db.commit(); db.refresh(form)
    return _form(form)


@router.post("/projects/{project_id}/suggestions", response_model=FormSuggestionsResponse)
def preview_form_suggestions(
    project_id: str,
    payload: FormSuggestionsRequest,
    request: Request,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> FormSuggestionsResponse:
    project = _authorized_project(db, project_id, current_user.id, request)
    analysis_resp = None
    if payload.source_type == "analysis_run":
        if not payload.analysis_run_id:
            raise HTTPException(422, "analysis_run_id is required when source_type is analysis_run")
        analysis_resp = _load_project_run(db, project.id, payload.analysis_run_id)
    try:
        return build_form_suggestions(
            project_id=project.id,
            project_name=project.name,
            project_type=project.project_type,
            ledger_snapshot=project.requirement_ledger,
            request=payload,
            analysis_response=analysis_resp,
        )
    except KeyError as exc:
        raise HTTPException(422, str(exc)) from exc


def _apply_publish(db: Session, form: ClarificationForm) -> str:
    """Validate and transition a draft form to published without committing."""
    _draft(form)
    if not form.questions:
        raise HTTPException(422, "A form must contain at least one question")
    now = utc_now()
    if form.expires_at is not None and _utc_datetime(form.expires_at) <= now:
        raise HTTPException(422, "Cannot publish an expired form")
    if form.project_id is not None:
        project = db.get(Project, form.project_id)
        ledger_snapshot = project.requirement_ledger if project else []
        for question in form.questions:
            prov = get_question_provenance(question.source_metadata)
            if prov is None:
                continue
            fresh, warnings = check_provenance_freshness(prov, ledger_snapshot)
            if not fresh:
                raise HTTPException(409, warnings[0] if warnings else "Draft contains stale or unconfirmed question linkage")
    raw = secrets.token_urlsafe(32)
    form.status = FormStatus.PUBLISHED
    form.published_at = now
    form.public_token_digest = _digest(raw)
    return raw


def _build_project_generated_draft(
    db: Session,
    project: Project,
    payload: GenerateFormRequest,
    user_id: str,
) -> ClarificationForm:
    current_fp = ledger_fingerprint(project.requirement_ledger)
    if payload.expected_ledger_fingerprint is not None and payload.expected_ledger_fingerprint != current_fp:
        raise HTTPException(409, "Project requirements have changed; reload suggestions before generating a draft.")
    analysis_resp = None
    if payload.source_type == "analysis_run":
        if not payload.analysis_run_id:
            raise HTTPException(422, "analysis_run_id is required when source_type is analysis_run")
        analysis_resp = _load_project_run(db, project.id, payload.analysis_run_id)
    try:
        suggestions_resp = build_form_suggestions(
            project_id=project.id,
            project_name=project.name,
            project_type=project.project_type,
            ledger_snapshot=project.requirement_ledger,
            request=FormSuggestionsRequest(
                source_type=payload.source_type,
                analysis_run_id=payload.analysis_run_id,
                question_ids=payload.question_ids,
                blocking_only=payload.blocking_only,
                max_questions=payload.max_questions,
            ),
            analysis_response=analysis_resp,
        )
    except KeyError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not suggestions_resp.suggestions:
        raise HTTPException(422, "No eligible clarification questions available to generate a form")
    if any(item.provenance.linkage_status == "stale" for item in suggestions_resp.suggestions):
        raise HTTPException(409, "Selected questions reference stale or removed requirements; reload suggestions.")
    questions = suggestions_to_question_creates(suggestions_resp.suggestions)
    return _create_draft_form(
        db,
        project_id=project.id,
        user_id=user_id,
        title=payload.title,
        description=payload.description,
        brief_summary=payload.brief_summary or "",
        expires_at=payload.expires_at,
        max_submissions=payload.max_submissions,
        source_metadata={
            "generated_from": payload.source_type,
            "analysis_run_id": payload.analysis_run_id,
            "ledger_fingerprint": current_fp,
        },
        questions=questions,
    )


def _build_standalone_generated_draft(
    db: Session,
    chat: Chat,
    payload: GenerateFormRequest,
    user_id: str,
) -> ClarificationForm:
    if payload.source_type != "analysis_run":
        raise HTTPException(422, "Standalone chats must generate forms from an analysis_run")
    if not payload.analysis_run_id:
        raise HTTPException(422, "analysis_run_id is required when source_type is analysis_run")
    analysis_resp = _standalone_analysis_response(db, chat.id, payload.analysis_run_id)
    try:
        suggestions_resp = build_form_suggestions(
            project_id=f"standalone:{chat.id}",
            project_name=chat.title or "Standalone chat",
            project_type="unknown",
            ledger_snapshot=None,
            request=FormSuggestionsRequest(
                source_type=payload.source_type,
                analysis_run_id=payload.analysis_run_id,
                question_ids=payload.question_ids,
                blocking_only=payload.blocking_only,
                max_questions=payload.max_questions,
            ),
            analysis_response=analysis_resp,
        )
    except KeyError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not suggestions_resp.suggestions:
        raise HTTPException(422, "No eligible clarification questions available to generate a form")
    questions = suggestions_to_question_creates(suggestions_resp.suggestions)
    return _create_draft_form(
        db,
        project_id=None,
        user_id=user_id,
        chat_id=chat.id,
        title=payload.title,
        description=payload.description,
        brief_summary=payload.brief_summary or "",
        expires_at=payload.expires_at,
        max_submissions=payload.max_submissions,
        source_metadata={
            "generated_from": payload.source_type,
            "analysis_run_id": payload.analysis_run_id,
            "standalone_chat_id": chat.id,
        },
        questions=questions,
    )


@router.post("/projects/{project_id}/generate", response_model=FormResponse, status_code=201)
def generate_form_draft(
    project_id: str,
    payload: GenerateFormRequest,
    request: Request,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> FormResponse:
    project = _authorized_project(db, project_id, current_user.id, request)
    form = _build_project_generated_draft(db, project, payload, current_user.id)
    db.commit(); db.refresh(form)
    return _form(form)


@router.post("/projects/{project_id}/generate-and-publish", response_model=PublishResponse, status_code=201)
def generate_and_publish_project_form(
    project_id: str,
    payload: GenerateFormRequest,
    request: Request,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> PublishResponse:
    project = _authorized_project(db, project_id, current_user.id, request)
    try:
        form = _build_project_generated_draft(db, project, payload, current_user.id)
        raw = _apply_publish(db, form)
        db.commit()
        db.refresh(form)
        return PublishResponse(**_form(form).model_dump(), public_token=raw, share_url=_share_url(raw))
    except Exception:
        db.rollback()
        raise

@router.post("/chats/{chat_id}/suggestions", response_model=FormSuggestionsResponse)
def preview_standalone_form_suggestions(
    chat_id: str,
    payload: FormSuggestionsRequest,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> FormSuggestionsResponse:
    """Standalone counterpart of /projects/{project_id}/suggestions."""
    chat = _require_standalone_chat(db, chat_id, current_user.id)
    if payload.source_type != "analysis_run":
        raise HTTPException(422, "Standalone chats must build suggestions from an analysis_run")
    if not payload.analysis_run_id:
        raise HTTPException(422, "analysis_run_id is required when source_type is analysis_run")
    analysis_resp = _standalone_analysis_response(db, chat.id, payload.analysis_run_id)
    try:
        return build_form_suggestions(
            project_id=f"standalone:{chat.id}",
            project_name=chat.title or "Standalone chat",
            project_type="unknown",
            ledger_snapshot=None,
            request=payload,
            analysis_response=analysis_resp,
        )
    except KeyError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/chats/{chat_id}/generate", response_model=FormResponse, status_code=201)
def generate_standalone_form_draft(
    chat_id: str,
    payload: GenerateFormRequest,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> FormResponse:
    chat = _require_standalone_chat(db, chat_id, current_user.id)
    form = _build_standalone_generated_draft(db, chat, payload, current_user.id)
    db.commit(); db.refresh(form)
    return _form(form)


@router.post("/chats/{chat_id}/generate-and-publish", response_model=PublishResponse, status_code=201)
def generate_and_publish_standalone_form(
    chat_id: str,
    payload: GenerateFormRequest,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> PublishResponse:
    chat = _require_standalone_chat(db, chat_id, current_user.id)
    try:
        form = _build_standalone_generated_draft(db, chat, payload, current_user.id)
        raw = _apply_publish(db, form)
        db.commit()
        db.refresh(form)
        return PublishResponse(**_form(form).model_dump(), public_token=raw, share_url=_share_url(raw))
    except Exception:
        db.rollback()
        raise


@router.get("/chats/{chat_id}", response_model=list[FormSummary])
def list_chat_forms(
    chat_id: str,
    offset: int = 0,
    limit: int = 50,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> list[FormSummary]:
    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(422, "Invalid pagination")
    _require_standalone_chat(db, chat_id, current_user.id)
    forms = db.scalars(
        select(ClarificationForm)
        .options(selectinload(ClarificationForm.submissions))
        .where(ClarificationForm.chat_id == chat_id, ClarificationForm.created_by_user_id == current_user.id)
        .order_by(ClarificationForm.created_at.desc(), ClarificationForm.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [FormSummary(id=f.id, project_id=f.project_id, chat_id=f.chat_id, title=f.title, status=f.status, expires_at=f.expires_at, published_at=f.published_at, submission_count=len(f.submissions)) for f in forms]


@router.get("/manage/{form_id}", response_model=FormResponse)
def get_form(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    return _form(_private_form(db, form_id, current_user.id))

@router.patch("/manage/{form_id}", response_model=FormResponse)
def update_form(form_id: str, payload: FormUpdate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    form = _private_form(db, form_id, current_user.id); _draft(form)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(form, key, value.strip() if key == "title" and isinstance(value, str) else value)
    db.commit(); return _form(form)

@router.post("/manage/{form_id}/questions", response_model=QuestionResponse, status_code=201)
def add_question(form_id: str, payload: QuestionCreate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> QuestionResponse:
    form = _private_form(db, form_id, current_user.id); _draft(form)
    if len(form.questions) >= 100:
        raise HTTPException(422, "A form cannot contain more than 100 questions")
    if db.scalar(select(ClarificationFormQuestion).where(ClarificationFormQuestion.form_id == form.id, ClarificationFormQuestion.display_order == payload.display_order)):
        raise HTTPException(409, "Question display order already exists")
    question = _stored(payload.model_copy(update={"source_metadata": strip_untrusted_provenance(payload.source_metadata)}), form.id); db.add(question); db.commit(); db.refresh(question); return _q(question)

@router.patch("/manage/{form_id}/questions/{question_id}", response_model=QuestionResponse)
def update_question(form_id: str, question_id: str, payload: QuestionUpdate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> QuestionResponse:
    form = _private_form(db, form_id, current_user.id); _draft(form)
    question = db.scalar(select(ClarificationFormQuestion).where(ClarificationFormQuestion.id == question_id, ClarificationFormQuestion.form_id == form.id))
    if question is None: raise HTTPException(404, "Question not found")
    values = payload.model_dump(exclude_unset=True, mode="json")
    try:
        candidate = QuestionDefinition(question_text=values.get("question_text", question.question_text), question_type=values.get("question_type", question.question_type), description=values.get("description", question.description), required=values.get("required", question.required), display_order=question.display_order, options=values.get("options", question.options or []), validation_config=values.get("validation_config", question.validation_config or {}), source_metadata=question.source_metadata or {})
    except Exception as exc:
        raise HTTPException(422, "Invalid question definition") from exc
    old_text, old_type, old_options = question.question_text, question.question_type, list(question.options or [])
    new_options = [x.model_dump(mode="json") for x in candidate.options]
    question.question_text, question.question_type, question.description, question.required = candidate.question_text, candidate.question_type.value, candidate.description, candidate.required
    question.options = new_options; question.validation_config = candidate.validation_config.model_dump(mode="json", exclude_none=True)
    question.source_metadata = mark_provenance_on_edit(question.source_metadata, old_text=old_text, new_text=question.question_text, old_type=old_type, new_type=question.question_type, old_options=old_options, new_options=new_options)
    db.commit(); return _q(question)


@router.post("/manage/{form_id}/questions/{question_id}/confirm-linkage", response_model=QuestionResponse)
def confirm_question_linkage(form_id: str, question_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> QuestionResponse:
    form = _private_form(db, form_id, current_user.id); _draft(form)
    question = db.scalar(select(ClarificationFormQuestion).where(ClarificationFormQuestion.id == question_id, ClarificationFormQuestion.form_id == form.id))
    if question is None:
        raise HTTPException(404, "Question not found")
    prov = get_question_provenance(question.source_metadata)
    if prov is None:
        raise HTTPException(422, "Question has no integration provenance")
    project = db.get(Project, form.project_id) if form.project_id else None
    fresh, warnings = check_provenance_freshness(prov.model_copy(update={"linkage_status": "verified"}), project.requirement_ledger if project else [])
    if not fresh and prov.stable_requirement_ids:
        raise HTTPException(409, warnings[0] if warnings else "Linked requirements are no longer current")
    updated = prov.model_copy(update={"linkage_status": "unlinked" if not prov.stable_requirement_ids else "verified", "warnings": []})
    question.source_metadata = attach_provenance(question.source_metadata, updated)
    db.commit(); db.refresh(question); return _q(question)

@router.post("/manage/{form_id}/questions/order", response_model=FormResponse)
def reorder_questions(form_id: str, payload: OrderUpdate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    form = _private_form(db, form_id, current_user.id); _draft(form); questions = {q.id: q for q in form.questions}
    if set(payload.question_ids) != set(questions) or len(payload.question_ids) != len(questions): raise HTTPException(422, "Order must contain every question exactly once")
    for i, qid in enumerate(payload.question_ids, 1): questions[qid].display_order = -i
    db.flush()
    for i, qid in enumerate(payload.question_ids, 1): questions[qid].display_order = i
    db.commit(); return _form(form)

@router.get("/projects/{project_id}", response_model=list[FormSummary])
def list_project_forms(project_id: str, offset: int = 0, limit: int = 50, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> list[FormSummary]:
    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(422, "Invalid pagination")
    project = db.scalar(select(Project).where(Project.id == project_id, Project.user_id == current_user.id))
    if project is None:
        raise HTTPException(404, "Project not found")
    forms = db.scalars(select(ClarificationForm).options(selectinload(ClarificationForm.submissions)).where(ClarificationForm.project_id == project_id).order_by(ClarificationForm.created_at.desc(), ClarificationForm.id).offset(offset).limit(limit)).all()
    return [FormSummary(id=f.id, project_id=f.project_id, chat_id=f.chat_id, title=f.title, status=f.status, expires_at=f.expires_at, published_at=f.published_at, submission_count=len(f.submissions)) for f in forms]

@router.delete("/manage/{form_id}/questions/{question_id}", status_code=204)
def delete_question(form_id: str, question_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> None:
    form = _private_form(db, form_id, current_user.id); _draft(form)
    question = db.scalar(select(ClarificationFormQuestion).where(ClarificationFormQuestion.id == question_id, ClarificationFormQuestion.form_id == form.id))
    if question is None:
        raise HTTPException(404, "Question not found")
    db.delete(question); db.flush()
    remaining = db.scalars(select(ClarificationFormQuestion).where(ClarificationFormQuestion.form_id == form.id).order_by(ClarificationFormQuestion.display_order, ClarificationFormQuestion.id)).all()
    for order, item in enumerate(remaining, 1): item.display_order = -order
    db.flush()
    for order, item in enumerate(remaining, 1): item.display_order = order
    db.commit()

@router.post("/manage/{form_id}/duplicate", response_model=FormResponse, status_code=201)
def duplicate_form(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    source = _private_form(db, form_id, current_user.id)
    if source.status != FormStatus.DRAFT:
        raise HTTPException(409, "Only drafts can be duplicated")
    form = ClarificationForm(project_id=source.project_id, chat_id=source.chat_id, created_by_user_id=current_user.id, title=f"{source.title} (copy)", description=source.description, brief_summary=source.brief_summary, max_submissions=source.max_submissions, source_metadata=strip_untrusted_provenance(source.source_metadata))
    db.add(form); db.flush()
    form.questions = [ClarificationFormQuestion(id=new_id(), form_id=form.id, question_text=q.question_text, question_type=q.question_type, description=q.description, display_order=q.display_order, required=q.required, options=q.options or [], validation_config=q.validation_config or {}, source_metadata=sanitize_provenance_for_duplicate(q.source_metadata)) for q in source.questions]
    db.commit(); db.refresh(form); return _form(form)

@router.delete("/manage/{form_id}", status_code=204)
def delete_draft(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> None:
    form = _private_form(db, form_id, current_user.id); _draft(form); db.delete(form); db.commit()

@router.post("/manage/{form_id}/publish", response_model=PublishResponse)
def publish_form(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> PublishResponse:
    form = _private_form(db, form_id, current_user.id)
    raw = _apply_publish(db, form)
    db.commit(); return PublishResponse(**_form(form).model_dump(), public_token=raw, share_url=_share_url(raw))

@router.post("/manage/{form_id}/rotate-token", response_model=PublishResponse)
def rotate_token(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> PublishResponse:
    form = _private_form(db, form_id, current_user.id)
    if form.status != FormStatus.PUBLISHED: raise HTTPException(409, "Only published forms have public tokens")
    raw = secrets.token_urlsafe(32); form.public_token_digest = _digest(raw); db.commit()
    return PublishResponse(**_form(form).model_dump(), public_token=raw, share_url=_share_url(raw))

@router.post("/manage/{form_id}/close", response_model=FormResponse)
def close_form(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    form = _private_form(db, form_id, current_user.id)
    if form.status != FormStatus.PUBLISHED: raise HTTPException(409, "Only published forms can be closed")
    form.status, form.closed_at = FormStatus.CLOSED, utc_now(); db.commit(); return _form(form)

@router.post("/manage/{form_id}/revoke", response_model=FormResponse)
def revoke_form(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    form = _private_form(db, form_id, current_user.id)
    if form.status not in {FormStatus.PUBLISHED, FormStatus.CLOSED}: raise HTTPException(409, "Only published forms can be revoked")
    form.status, form.revoked_at, form.public_token_digest = FormStatus.REVOKED, utc_now(), None; db.commit(); return _form(form)

@router.get("/{token}", response_model=PublicFormResponse)
def read_public_form(token: str, request: Request, db: Session = Depends(get_db)) -> PublicFormResponse:
    _check_public_limit(request, "read"); return _public(_public_form(db, token))

@router.post("/{token}/submit", response_model=SubmissionResponse, status_code=201)
def submit_form(token: str, payload: SubmissionRequest, request: Request, db: Session = Depends(get_db)) -> SubmissionResponse:
    _check_public_limit(request, "submit")
    form = _public_form(db, token, lock=True)
    form_id = form.id
    by_id = {q.id: q for q in form.questions}
    if set(payload.answers) - set(by_id): raise HTTPException(422, "Answers contain an unknown question")
    validated = {}
    for question in form.questions:
        if question.id not in payload.answers:
            if question.required: raise HTTPException(422, f"Answer required for question {question.id}")
            continue
        try: validated[question.id] = validate_answer(question, payload.answers[question.id])
        except ValueError as exc: raise HTTPException(422, f"Invalid answer for question {question.id}: {exc}") from exc
    validated = {question_id: value for question_id, value in validated.items() if value is not None}
    existing = None
    if payload.idempotency_key:
        existing = db.scalar(select(ClarificationFormSubmission).options(selectinload(ClarificationFormSubmission.answers)).where(ClarificationFormSubmission.form_id == form_id, ClarificationFormSubmission.idempotency_key == payload.idempotency_key))
        if existing is not None:
            old_answers = {a.question_id: a.answer_value for a in existing.answers}
            if _canonical_submission(validated, payload.respondent_name, str(payload.respondent_email) if payload.respondent_email else None) != _canonical_submission(old_answers, existing.respondent_name, existing.respondent_email):
                raise HTTPException(409, "Idempotency key was already used with different content")
            return SubmissionResponse(id=existing.id, form_id=form_id, respondent_name=existing.respondent_name, respondent_email=existing.respondent_email, submitted_at=existing.submitted_at, answers=old_answers)
    count = db.scalar(select(func.count()).select_from(ClarificationFormSubmission).where(ClarificationFormSubmission.form_id == form_id)) or 0
    if count >= form.max_submissions:
        raise HTTPException(409, "Submission limit reached")
    submission = ClarificationFormSubmission(form_id=form_id, respondent_name=payload.respondent_name, respondent_email=str(payload.respondent_email) if payload.respondent_email else None, idempotency_key=payload.idempotency_key)
    submission.answers = [ClarificationFormAnswer(question_id=qid, answer_value=value) for qid, value in validated.items()]
    db.add(submission)
    try: db.commit()
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "Submission could not be saved") from exc
    db.refresh(submission)
    return SubmissionResponse(id=submission.id, form_id=form_id, respondent_name=submission.respondent_name, respondent_email=submission.respondent_email, submitted_at=submission.submitted_at, answers=validated)

def _developer(item: ClarificationFormSubmission) -> DeveloperSubmissionResponse:
    return DeveloperSubmissionResponse(id=item.id, form_id=item.form_id, respondent_name=item.respondent_name, respondent_email=item.respondent_email, submitted_at=item.submitted_at, answers={a.question_id: a.answer_value for a in item.answers}, review_status=item.review_status, reviewed_at=item.reviewed_at, developer_note=item.developer_note)

@router.get("/manage/{form_id}/submissions", response_model=list[DeveloperSubmissionResponse])
def list_submissions(form_id: str, offset: int = 0, limit: int = 50, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> list[DeveloperSubmissionResponse]:
    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(422, "Invalid pagination")
    form = _private_form(db, form_id, current_user.id)
    rows = db.scalars(select(ClarificationFormSubmission).options(selectinload(ClarificationFormSubmission.answers)).where(ClarificationFormSubmission.form_id == form.id).order_by(ClarificationFormSubmission.submitted_at.desc(), ClarificationFormSubmission.id).offset(offset).limit(limit)).all()
    return [_developer(row) for row in rows]

@router.get("/manage/{form_id}/submissions/{submission_id}", response_model=DeveloperSubmissionResponse)
def get_submission(form_id: str, submission_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> DeveloperSubmissionResponse:
    form = _private_form(db, form_id, current_user.id)
    row = db.scalar(select(ClarificationFormSubmission).options(selectinload(ClarificationFormSubmission.answers)).where(ClarificationFormSubmission.id == submission_id, ClarificationFormSubmission.form_id == form.id))
    if row is None: raise HTTPException(404, "Submission not found")
    return _developer(row)

@router.patch("/manage/{form_id}/submissions/{submission_id}/review", response_model=DeveloperSubmissionResponse)
def review_submission(form_id: str, submission_id: str, payload: ReviewUpdate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> DeveloperSubmissionResponse:
    form = _private_form(db, form_id, current_user.id)
    row = db.scalar(select(ClarificationFormSubmission).options(selectinload(ClarificationFormSubmission.answers)).where(ClarificationFormSubmission.id == submission_id, ClarificationFormSubmission.form_id == form.id))
    if row is None: raise HTTPException(404, "Submission not found")
    row.review_status = payload.review_status; row.reviewed_at = utc_now() if payload.review_status == "reviewed" else None; row.reviewed_by_user_id = current_user.id if payload.review_status == "reviewed" else None; row.developer_note = payload.developer_note
    db.commit(); return _developer(row)


@router.post("/manage/{form_id}/submissions/{submission_id}/apply-preview", response_model=ApplyPreviewResponse)
def preview_submission_application(
    form_id: str,
    submission_id: str,
    payload: ApplyPreviewRequest,
    request: Request,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ApplyPreviewResponse:
    form = _private_form(db, form_id, current_user.id)
    if form.project_id is None:
        raise HTTPException(409, "Standalone forms cannot be applied to a project ledger")
    project = _authorized_project(db, form.project_id, current_user.id, request)
    sub = db.scalar(
        select(ClarificationFormSubmission)
        .options(selectinload(ClarificationFormSubmission.answers))
        .where(ClarificationFormSubmission.id == submission_id, ClarificationFormSubmission.form_id == form.id)
    )
    if sub is None:
        raise HTTPException(404, "Submission not found")
    try:
        return build_apply_preview(form=form, submission=sub, project=project, question_ids=payload.question_ids)
    except ApplicationPolicyError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/manage/{form_id}/submissions/{submission_id}/apply", response_model=ApplySubmissionResponse)
async def apply_submission(
    form_id: str,
    submission_id: str,
    payload: ApplySubmissionRequest,
    request: Request,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
    provider: GeminiProvider = Depends(get_analysis_provider),
) -> ApplySubmissionResponse:
    form = _private_form(db, form_id, current_user.id)
    if form.project_id is None:
        raise HTTPException(409, "Standalone forms cannot be applied to a project ledger")
    project = _authorized_project(db, form.project_id, current_user.id, request)
    try:
        result = await apply_clarification_submission(
            db,
            form_id=form.id,
            submission_id=submission_id,
            project_id=project.id,
            user_id=current_user.id,
            question_ids=payload.question_ids,
            idempotency_key=payload.request_token,
            expected_ledger_fingerprint=payload.expected_ledger_fingerprint,
            chat_id=payload.chat_id,
            provider=provider,
        )
        return ApplySubmissionResponse.model_validate(result)
    except ApplicationPolicyError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/manage/{form_id}/submissions/{submission_id}/application", response_model=ApplicationStatusResponse)
def get_submission_application(
    form_id: str,
    submission_id: str,
    request: Request,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ApplicationStatusResponse:
    form = _private_form(db, form_id, current_user.id)
    if form.project_id is None:
        raise HTTPException(404, "Application not found")
    _authorized_project(db, form.project_id, current_user.id, request)
    row = db.scalar(
        select(ClarificationFormApplication)
        .where(
            ClarificationFormApplication.form_id == form.id,
            ClarificationFormApplication.submission_id == submission_id,
        )
        .order_by(ClarificationFormApplication.created_at.desc())
    )
    if row is None:
        raise HTTPException(404, "Application not found")
    return ApplicationStatusResponse(
        application_id=row.id,
        submission_id=row.submission_id,
        form_id=row.form_id,
        project_id=row.project_id,
        status=row.status,
        selected_question_ids=row.selected_question_ids or [],
        resulting_analysis_run_id=row.resulting_analysis_run_id,
        result_summary=row.result_summary or {},
        failure_code=row.failure_code,
        created_at=row.created_at,
        completed_at=row.completed_at,
    )
