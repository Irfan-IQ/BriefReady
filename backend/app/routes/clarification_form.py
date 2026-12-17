"""Persistent, pipeline-independent client clarification forms."""

from __future__ import annotations

import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.auth import check_rate_limit, current_user_required
from app.clarification_forms import (
    DeveloperSubmissionResponse, FormCreate, FormResponse, FormStatus, FormUpdate,
    OrderUpdate, PublishResponse, PublicFormResponse, QuestionCreate, QuestionDefinition, QuestionResponse,
    QuestionUpdate, ReviewUpdate, SubmissionRequest, SubmissionResponse, validate_answer,
)
from app.db import get_db
from app.models import ClarificationForm, ClarificationFormAnswer, ClarificationFormQuestion, ClarificationFormSubmission, Project, User, new_id, utc_now

router = APIRouter(prefix="/api/v1/clarification-form", tags=["clarification-form"])

def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

def _private_form(db: Session, form_id: str, user_id: str) -> ClarificationForm:
    form = db.scalar(select(ClarificationForm).options(selectinload(ClarificationForm.questions)).where(ClarificationForm.id == form_id, ClarificationForm.created_by_user_id == user_id))
    if form is None:
        raise HTTPException(404, "Form not found")
    return form

def _public_form(db: Session, token: str) -> ClarificationForm:
    form = db.scalar(select(ClarificationForm).options(selectinload(ClarificationForm.questions)).where(ClarificationForm.public_token_digest == _digest(token)))
    now = utc_now()
    if form is None or form.status != FormStatus.PUBLISHED or form.revoked_at or form.closed_at or (form.expires_at and form.expires_at <= now):
        raise HTTPException(404, "Form not found or expired")
    return form

def _q(q: ClarificationFormQuestion) -> QuestionResponse:
    return QuestionResponse(id=q.id, question_text=q.question_text, question_type=q.question_type, description=q.description, required=q.required, display_order=q.display_order, options=q.options or [], validation_config=q.validation_config or {}, source_metadata=q.source_metadata or {}, created_at=q.created_at, updated_at=q.updated_at)

def _form(form: ClarificationForm) -> FormResponse:
    return FormResponse(id=form.id, project_id=form.project_id, title=form.title, description=form.description, brief_summary=form.brief_summary, status=form.status, expires_at=form.expires_at, published_at=form.published_at, closed_at=form.closed_at, revoked_at=form.revoked_at, created_at=form.created_at, updated_at=form.updated_at, questions=[_q(q) for q in sorted(form.questions, key=lambda x: x.display_order)])

def _public(form: ClarificationForm) -> PublicFormResponse:
    return PublicFormResponse(id=form.id, title=form.title, description=form.description, brief_summary=form.brief_summary, expires_at=form.expires_at, questions=[_q(q) for q in sorted(form.questions, key=lambda x: x.display_order)])

def _stored(payload: QuestionDefinition, form_id: str) -> ClarificationFormQuestion:
    return ClarificationFormQuestion(id=new_id(), form_id=form_id, question_text=payload.question_text, question_type=payload.question_type.value, description=payload.description, display_order=payload.display_order, required=payload.required, options=[x.model_dump(mode="json") for x in payload.options], validation_config=payload.validation_config.model_dump(mode="json", exclude_none=True), source_metadata=payload.source_metadata or {})

def _draft(form: ClarificationForm) -> None:
    if form.status != FormStatus.DRAFT:
        raise HTTPException(409, "Published forms cannot be edited")

@router.post("", response_model=FormResponse, status_code=201)
def create_form(payload: FormCreate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    project = db.scalar(select(Project).where(Project.id == payload.project_id, Project.user_id == current_user.id))
    if project is None:
        raise HTTPException(404, "Project not found")
    if len({q.display_order for q in payload.questions}) != len(payload.questions):
        raise HTTPException(422, "Question display_order values must be unique")
    form = ClarificationForm(project_id=project.id, created_by_user_id=current_user.id, title=payload.title.strip(), description=payload.description, brief_summary=payload.brief_summary, expires_at=payload.expires_at, source_metadata=payload.source_metadata or {})
    db.add(form); db.flush()
    form.questions = [_stored(q, form.id) for q in payload.questions]
    db.commit(); db.refresh(form)
    return _form(form)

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
    if db.scalar(select(ClarificationFormQuestion).where(ClarificationFormQuestion.form_id == form.id, ClarificationFormQuestion.display_order == payload.display_order)):
        raise HTTPException(409, "Question display order already exists")
    question = _stored(payload, form.id); db.add(question); db.commit(); db.refresh(question); return _q(question)

@router.patch("/manage/{form_id}/questions/{question_id}", response_model=QuestionResponse)
def update_question(form_id: str, question_id: str, payload: QuestionUpdate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> QuestionResponse:
    form = _private_form(db, form_id, current_user.id); _draft(form)
    question = db.scalar(select(ClarificationFormQuestion).where(ClarificationFormQuestion.id == question_id, ClarificationFormQuestion.form_id == form.id))
    if question is None: raise HTTPException(404, "Question not found")
    values = payload.model_dump(exclude_unset=True, mode="json")
    candidate = QuestionDefinition(question_text=values.get("question_text", question.question_text), question_type=values.get("question_type", question.question_type), description=values.get("description", question.description), required=values.get("required", question.required), display_order=question.display_order, options=values.get("options", question.options or []), validation_config=values.get("validation_config", question.validation_config or {}), source_metadata=question.source_metadata or {})
    question.question_text, question.question_type, question.description, question.required = candidate.question_text, candidate.question_type.value, candidate.description, candidate.required
    question.options = [x.model_dump(mode="json") for x in candidate.options]; question.validation_config = candidate.validation_config.model_dump(mode="json", exclude_none=True)
    db.commit(); return _q(question)

@router.post("/manage/{form_id}/questions/order", response_model=FormResponse)
def reorder_questions(form_id: str, payload: OrderUpdate, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> FormResponse:
    form = _private_form(db, form_id, current_user.id); _draft(form); questions = {q.id: q for q in form.questions}
    if set(payload.question_ids) != set(questions) or len(payload.question_ids) != len(questions): raise HTTPException(422, "Order must contain every question exactly once")
    for i, qid in enumerate(payload.question_ids, 1): questions[qid].display_order = -i
    db.flush()
    for i, qid in enumerate(payload.question_ids, 1): questions[qid].display_order = i
    db.commit(); return _form(form)

@router.post("/manage/{form_id}/publish", response_model=PublishResponse)
def publish_form(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> PublishResponse:
    form = _private_form(db, form_id, current_user.id); _draft(form)
    if not form.questions: raise HTTPException(422, "A form must contain at least one question")
    form.status = FormStatus.PUBLISHED; form.published_at = utc_now(); raw = secrets.token_urlsafe(32); form.public_token_digest = _digest(raw)
    db.commit(); return PublishResponse(**_form(form).model_dump(), public_token=raw)

@router.post("/manage/{form_id}/rotate-token", response_model=PublishResponse)
def rotate_token(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> PublishResponse:
    form = _private_form(db, form_id, current_user.id)
    if form.status != FormStatus.PUBLISHED: raise HTTPException(409, "Only published forms have public tokens")
    raw = secrets.token_urlsafe(32); form.public_token_digest = _digest(raw); db.commit()
    return PublishResponse(**_form(form).model_dump(), public_token=raw)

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
    check_rate_limit(request, bucket="clarification-public-read", limit=60, window_seconds=60); return _public(_public_form(db, token))

@router.post("/{token}/submit", response_model=SubmissionResponse, status_code=201)
def submit_form(token: str, payload: SubmissionRequest, request: Request, db: Session = Depends(get_db)) -> SubmissionResponse:
    check_rate_limit(request, bucket="clarification-public-submit", limit=10, window_seconds=60); form = _public_form(db, token)
    if payload.idempotency_key:
        existing = db.scalar(select(ClarificationFormSubmission).options(selectinload(ClarificationFormSubmission.answers)).where(ClarificationFormSubmission.form_id == form.id, ClarificationFormSubmission.idempotency_key == payload.idempotency_key))
        if existing is not None:
            return SubmissionResponse(id=existing.id, form_id=form.id, respondent_name=existing.respondent_name, respondent_email=existing.respondent_email, submitted_at=existing.submitted_at, answers={a.question_id: a.answer_value for a in existing.answers})
    by_id = {q.id: q for q in form.questions}
    if set(payload.answers) - set(by_id): raise HTTPException(422, "Answers contain an unknown question")
    validated = {}
    for question in form.questions:
        if question.id not in payload.answers:
            if question.required: raise HTTPException(422, f"Answer required for question {question.id}")
            continue
        try: validated[question.id] = validate_answer(question, payload.answers[question.id])
        except ValueError as exc: raise HTTPException(422, f"Invalid answer for question {question.id}: {exc}") from exc
    submission = ClarificationFormSubmission(form_id=form.id, respondent_name=payload.respondent_name, respondent_email=payload.respondent_email, idempotency_key=payload.idempotency_key)
    submission.answers = [ClarificationFormAnswer(question_id=qid, answer_value=value) for qid, value in validated.items() if value is not None]
    db.add(submission)
    try: db.commit()
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "Submission could not be saved") from exc
    db.refresh(submission)
    return SubmissionResponse(id=submission.id, form_id=form.id, respondent_name=submission.respondent_name, respondent_email=submission.respondent_email, submitted_at=submission.submitted_at, answers=validated)

def _developer(item: ClarificationFormSubmission) -> DeveloperSubmissionResponse:
    return DeveloperSubmissionResponse(id=item.id, form_id=item.form_id, respondent_name=item.respondent_name, respondent_email=item.respondent_email, submitted_at=item.submitted_at, answers={a.question_id: a.answer_value for a in item.answers}, review_status=item.review_status, reviewed_at=item.reviewed_at, developer_note=item.developer_note)

@router.get("/manage/{form_id}/submissions", response_model=list[DeveloperSubmissionResponse])
def list_submissions(form_id: str, current_user: User = Depends(current_user_required), db: Session = Depends(get_db)) -> list[DeveloperSubmissionResponse]:
    form = _private_form(db, form_id, current_user.id)
    rows = db.scalars(select(ClarificationFormSubmission).options(selectinload(ClarificationFormSubmission.answers)).where(ClarificationFormSubmission.form_id == form.id).order_by(ClarificationFormSubmission.submitted_at.desc())).all()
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
