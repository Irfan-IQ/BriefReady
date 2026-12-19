"""Seed and in-place refresh service for the Pulse Booking Platform demo workspace."""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session as DbSession

from app.clarification_form_integration import (
    FormSuggestionsRequest,
    build_form_suggestions,
    ledger_fingerprint,
    suggestions_to_question_creates,
)
from app.clarification_forms import FormStatus
from app.demo.fixtures import (
    DEMO_CLIENT_NAME,
    DEMO_CONTEXT_FILES,
    DEMO_PROJECT_DESCRIPTION,
    DEMO_PROJECT_NAME,
    DEMO_PROJECT_TYPE,
    DEMO_SHARED_CONTEXT,
    build_pulse_stages,
)
from app.models import (
    AnalysisRun,
    BriefVersion,
    Chat,
    ClarificationForm,
    ClarificationFormQuestion,
    Message,
    Project,
    ProjectVersion,
    User,
    new_id,
    utc_now,
)
from app.version_tracking.capture import capture_project_version


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _create_published_pulse_form(
    db: DbSession,
    *,
    project: Project,
    user: User,
    stage1_run_id: str,
    stage1_response,
    stage1_ledger: list,
    created_at,
) -> tuple[ClarificationForm, str]:
    """Generate and publish a real ClarificationForm from the Pulse PDF open questions."""
    suggestions_resp = build_form_suggestions(
        project_id=project.id,
        project_name=project.name,
        project_type=project.project_type,
        ledger_snapshot=stage1_ledger,
        request=FormSuggestionsRequest(
            source_type="analysis_run",
            analysis_run_id=stage1_run_id,
            max_questions=10,
        ),
        analysis_response=stage1_response,
    )
    question_defs = suggestions_to_question_creates(suggestions_resp.suggestions)
    raw_token = secrets.token_urlsafe(32)
    form = ClarificationForm(
        project_id=project.id,
        chat_id=None,
        created_by_user_id=user.id,
        title="Pulse Booking Platform — Client Clarifications",
        description=(
            "Questions extracted from Section 7 of the Pulse Technologies Client Project Brief PDF "
            "(19 December 2026). Please confirm these decisions before Week 2 implementation begins."
        ),
        brief_summary="",
        status=FormStatus.PUBLISHED,
        published_at=created_at,
        public_token_digest=_token_digest(raw_token),
        max_submissions=25,
        source_metadata={
            "generated_from": "analysis_run",
            "analysis_run_id": stage1_run_id,
            "ledger_fingerprint": ledger_fingerprint(stage1_ledger),
            "demo_seed": True,
        },
        created_at=created_at,
        updated_at=created_at,
    )
    db.add(form)
    db.flush()
    form.questions = [
        ClarificationFormQuestion(
            id=new_id(),
            form_id=form.id,
            question_text=q.question_text,
            question_type=q.question_type.value,
            description=q.description,
            display_order=q.display_order,
            required=q.required,
            options=[x.model_dump(mode="json") for x in q.options],
            validation_config=q.validation_config.model_dump(mode="json", exclude_none=True),
            source_metadata=q.source_metadata or {},
        )
        for q in question_defs
    ]
    db.flush()
    return form, raw_token


def _populate_demo_project(db: DbSession, project: Project, user: User) -> tuple[Project, str]:
    """Populate a demo Project with Pulse PDF baseline (V1), simulated V2 comparison, and published form."""
    base_time = utc_now() - timedelta(hours=2)
    project.name = DEMO_PROJECT_NAME
    project.description = DEMO_PROJECT_DESCRIPTION
    project.client_name = DEMO_CLIENT_NAME
    project.project_type = DEMO_PROJECT_TYPE
    project.shared_context = DEMO_SHARED_CONTEXT
    project.shared_context_reviewed = True
    project.context_files = list(DEMO_CONTEXT_FILES)
    project.requirement_ledger = []
    project.updated_at = base_time + timedelta(hours=1)
    db.flush()

    stages = build_pulse_stages()
    stage1_run_id = ""
    stage1_resp = None
    stage1_ledger: list = []

    for idx, stage in enumerate(stages):
        stage_time = base_time + timedelta(hours=idx)
        chat = Chat(
            project_id=project.id,
            user_id=user.id,
            title=stage["title"],
            created_at=stage_time,
            updated_at=stage_time,
        )
        db.add(chat)
        db.flush()

        msg = Message(
            chat_id=chat.id,
            role="client",
            content=stage["text"],
            created_at=stage_time,
        )
        db.add(msg)
        db.flush()

        resp = stage["response"]
        run_id = new_id()
        resp_with_run_id = resp.model_copy(update={"analysis_id": run_id})
        run = AnalysisRun(
            id=run_id,
            chat_id=chat.id,
            source_message_id=msg.id,
            input_json=resp_with_run_id.input.model_dump(mode="json"),
            response_json=resp_with_run_id.model_dump(mode="json"),
            created_at=stage_time,
        )
        db.add(run)
        db.flush()

        db.add(
            BriefVersion(
                analysis_run_id=run.id,
                version=1,
                content=resp_with_run_id.brief_markdown,
                created_at=stage_time,
            )
        )

        if idx == 0:
            stage1_run_id = run.id
            stage1_resp = resp_with_run_id
            stage1_ledger = stage["ledger"]

        project.requirement_ledger = stage["ledger"]
        db.flush()

        op_nonce = secrets.token_hex(4)
        version = capture_project_version(
            db,
            project=project,
            user_id=user.id,
            trigger=stage["trigger"],
            operation_id=f"demo-seed:{project.id}:v{idx + 1}:{op_nonce}",
            ledger=stage["ledger"],
            source_metadata={
                "demo_seed": True,
                "simulated": idx > 0,
                "chat_id": chat.id,
                "analysis_run_id": run.id,
                "stage": idx + 1,
                "source_document": DEMO_CONTEXT_FILES[0]["name"],
            },
        )
        version.title = stage["version_title"]
        version.description = stage["version_description"]
        version.created_at = stage_time
        db.flush()

    # Keep the live project requirement ledger on the authoritative Stage 1 PDF baseline
    # so the 4 Section 7 open questions stay fresh and actionable for Generate Client Form.
    # Stage 2 remains available as a clearly labeled [Simulated] Version Tracker snapshot.
    if stage1_ledger:
        project.requirement_ledger = stage1_ledger
        db.flush()

    raw_token = ""
    if stage1_resp is not None and stage1_run_id:
        _, raw_token = _create_published_pulse_form(
            db,
            project=project,
            user=user,
            stage1_run_id=stage1_run_id,
            stage1_response=stage1_resp,
            stage1_ledger=stage1_ledger,
            created_at=base_time + timedelta(minutes=15),
        )

    return project, raw_token


def seed_demo_workspace(db: DbSession, user: User) -> Project:
    """Create the prepopulated Pulse Booking Platform demo project for a new demo user."""
    base_time = utc_now() - timedelta(hours=2)
    project = Project(
        user_id=user.id,
        name=DEMO_PROJECT_NAME,
        description=DEMO_PROJECT_DESCRIPTION,
        client_name=DEMO_CLIENT_NAME,
        project_type=DEMO_PROJECT_TYPE,
        shared_context=DEMO_SHARED_CONTEXT,
        shared_context_reviewed=True,
        context_files=list(DEMO_CONTEXT_FILES),
        created_at=base_time,
        updated_at=base_time + timedelta(hours=1),
    )
    db.add(project)
    db.flush()
    project, _ = _populate_demo_project(db, project, user)
    return project


def reseed_existing_demo_project(db: DbSession, project: Project, user: User) -> tuple[Project, str]:
    """Replace an existing demo project's content in-place while preserving project/user IDs and sessions."""
    # Delete ONLY records scoped to this demo project
    db.execute(delete(ClarificationForm).where(ClarificationForm.project_id == project.id))
    db.execute(delete(ProjectVersion).where(ProjectVersion.project_id == project.id))
    db.execute(delete(Chat).where(Chat.project_id == project.id))
    db.flush()
    return _populate_demo_project(db, project, user)
