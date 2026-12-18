from datetime import timedelta

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.clarification_form_integration import (
    ApplicationPolicyError,
    claim_submission_application,
    fail_submission_application,
    finalize_submission_application,
)
from app.clarification_forms import FormStatus, QuestionType
from app.db import Base
from app.models import (
    AnalysisRun,
    Chat,
    ClarificationForm,
    ClarificationFormAnswer,
    ClarificationFormQuestion,
    ClarificationFormSubmission,
    Message,
    Project,
    User,
    utc_now,
)


def _seed():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    user = User(email="app@example.com", password_hash="x")
    db.add(user)
    db.flush()
    project = Project(user_id=user.id, name="App Project")
    db.add(project)
    db.flush()
    chat = Chat(project_id=project.id, user_id=user.id, title="Chat")
    db.add(chat)
    db.flush()
    msg = Message(chat_id=chat.id, role="client", content="Initial")
    db.add(msg)
    db.flush()
    run = AnalysisRun(chat_id=chat.id, source_message_id=msg.id, input_json={}, response_json={})
    db.add(run)
    db.flush()

    form1 = ClarificationForm(
        project_id=project.id, created_by_user_id=user.id, title="F1", status=FormStatus.PUBLISHED
    )
    form2 = ClarificationForm(
        project_id=project.id, created_by_user_id=user.id, title="F2", status=FormStatus.PUBLISHED
    )
    db.add_all([form1, form2])
    db.flush()
    q1 = ClarificationFormQuestion(
        form_id=form1.id, question_text="Budget?", question_type=QuestionType.NUMBER, display_order=1
    )
    q2 = ClarificationFormQuestion(
        form_id=form1.id, question_text="Date?", question_type=QuestionType.DATE, display_order=2
    )
    q_other = ClarificationFormQuestion(
        form_id=form2.id, question_text="Other?", question_type=QuestionType.SHORT_TEXT, display_order=1
    )
    db.add_all([q1, q2, q_other])
    db.flush()

    sub = ClarificationFormSubmission(form_id=form1.id, review_status="unreviewed")
    sub.answers = [
        ClarificationFormAnswer(question_id=q1.id, answer_value=50000),
        ClarificationFormAnswer(question_id=q2.id, answer_value="2027-01-15"),
    ]
    db.add(sub)
    db.commit()
    return engine, db, user, project, run, form1, q1, q2, q_other, sub


def test_application_table_and_review_selection_rules():
    engine, db, user, project, run, form1, q1, q2, q_other, sub = _seed()
    try:
        assert "clarification_form_applications" in inspect(engine).get_table_names()

        # Unreviewed submission rejected
        with pytest.raises(ApplicationPolicyError) as exc:
            claim_submission_application(
                db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
                user_id=user.id, question_ids=[q1.id], idempotency_key="k1",
            )
        assert exc.value.status_code == 409

        sub.review_status = "reviewed"
        db.commit()

        # Empty selection rejected
        with pytest.raises(ApplicationPolicyError) as exc:
            claim_submission_application(
                db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
                user_id=user.id, question_ids=[], idempotency_key="k1",
            )
        assert exc.value.status_code == 422

        # Cross-form / unknown question rejected
        with pytest.raises(ApplicationPolicyError) as exc:
            claim_submission_application(
                db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
                user_id=user.id, question_ids=[q_other.id], idempotency_key="k1",
            )
        assert exc.value.status_code == 422
    finally:
        db.close()
        engine.dispose()


def test_idempotency_lease_recovery_failure_retry_and_replay():
    engine, db, user, project, run, form1, q1, q2, _, sub = _seed()
    try:
        sub.review_status = "reviewed"
        db.commit()

        # 1. Claim attempt 1
        app1, replay1 = claim_submission_application(
            db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
            user_id=user.id, question_ids=[q1.id], idempotency_key="k1", lease_seconds=60,
        )
        assert replay1 is False
        old_attempt = app1.attempt_id

        # 2. Concurrent duplicate with active lease rejected
        with pytest.raises(ApplicationPolicyError) as exc:
            claim_submission_application(
                db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
                user_id=user.id, question_ids=[q1.id], idempotency_key="k1",
            )
        assert exc.value.code == "application_in_progress"

        # 3. Same key with different selection rejected
        with pytest.raises(ApplicationPolicyError) as exc:
            claim_submission_application(
                db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
                user_id=user.id, question_ids=[q1.id, q2.id], idempotency_key="k1",
            )
        assert exc.value.code == "idempotency_conflict"

        # 4. Simulate expired lease -> reclaim with new attempt_id
        app1.lease_expires_at = utc_now() - timedelta(seconds=5)
        db.commit()
        app2, replay2 = claim_submission_application(
            db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
            user_id=user.id, question_ids=[q1.id], idempotency_key="k1",
        )
        assert replay2 is False
        assert app2.id == app1.id
        assert app2.attempt_id != old_attempt

        # Old attempt cannot finalize after takeover
        with pytest.raises(ApplicationPolicyError) as exc:
            finalize_submission_application(
                db, application_id=app1.id, attempt_id=old_attempt,
                analysis_run_id=run.id, result_summary={}, evidence_manifest={},
            )
        assert exc.value.code == "attempt_superseded"

        # 5. Fail and retry
        fail_submission_application(db, application_id=app2.id, attempt_id=app2.attempt_id, failure_code="provider_timeout")
        app3, replay3 = claim_submission_application(
            db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
            user_id=user.id, question_ids=[q1.id], idempotency_key="k1",
        )
        assert replay3 is False
        assert app3.status == "processing"

        # 6. Finalize and verify replay + immutability
        finalize_submission_application(
            db, application_id=app3.id, attempt_id=app3.attempt_id,
            analysis_run_id=run.id, result_summary={"resolved": ["r1"]}, evidence_manifest={"items": []},
        )
        db.commit()

        replayed, is_replay = claim_submission_application(
            db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
            user_id=user.id, question_ids=[q1.id], idempotency_key="k1",
        )
        assert is_replay is True
        assert replayed.resulting_analysis_run_id == run.id

        # Second key on already-completed submission rejected
        with pytest.raises(ApplicationPolicyError) as exc:
            claim_submission_application(
                db, submission_id=sub.id, form_id=form1.id, project_id=project.id,
                user_id=user.id, question_ids=[q2.id], idempotency_key="k2",
            )
        assert exc.value.code == "already_applied"

        # Original answers unchanged
        db.refresh(sub)
        assert len(sub.answers) == 2
    finally:
        db.close()
        engine.dispose()
