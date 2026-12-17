from datetime import timedelta
import hashlib

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from app.clarification_forms import FormStatus, QuestionType, SubmissionRequest
from app.db import Base
from app.models import ClarificationForm, ClarificationFormQuestion, Project, User, utc_now
from app.routes.clarification_form import _public_form, submit_form


def _request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("testclient", 1234)})


def test_optional_null_answer_retry_matches_persisted_submission_and_response():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(email="clarifications@example.com", password_hash="test")
            db.add(user)
            db.flush()
            project = Project(user_id=user.id, name="Clarifications")
            db.add(project)
            db.flush()
            form = ClarificationForm(project_id=project.id, created_by_user_id=user.id, title="Questions",
                                     status=FormStatus.PUBLISHED, public_token_digest=None)
            db.add(form)
            db.flush()
            question = ClarificationFormQuestion(form_id=form.id, question_text="Optional", question_type=QuestionType.SHORT_TEXT,
                                                 display_order=1, required=False)
            db.add(question)
            db.commit()
            token = "a" * 32
            form.public_token_digest = hashlib.sha256(token.encode()).hexdigest()
            db.commit()

            payload = SubmissionRequest(answers={question.id: None}, idempotency_key="null-answer-key")
            first = submit_form(token, payload, _request(), db)
            second = submit_form(token, payload, _request(), db)

            assert first.answers == {}
            assert second.id == first.id
            assert second.answers == {}
            assert db.query(ClarificationFormQuestion).one().answers == []
    finally:
        engine.dispose()


@pytest.mark.parametrize("stored_expiration", [
    utc_now() + timedelta(hours=1),
    (utc_now() + timedelta(hours=1)).replace(tzinfo=None),
])
def test_public_form_expiration_accepts_naive_and_aware_database_timestamps(stored_expiration):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(email=f"expiry-{stored_expiration.tzinfo}@example.com", password_hash="test")
            db.add(user)
            db.flush()
            project = Project(user_id=user.id, name="Expiry")
            db.add(project)
            db.flush()
            form = ClarificationForm(project_id=project.id, created_by_user_id=user.id, title="Expiry",
                                     status=FormStatus.PUBLISHED, expires_at=stored_expiration,
                                     public_token_digest=hashlib.sha256(("b" * 32).encode()).hexdigest())
            db.add(form)
            db.commit()
            form = _public_form(db, "b" * 32)
            assert form.id
    finally:
        engine.dispose()
