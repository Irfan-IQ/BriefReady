"""Seed service for isolated demo workspaces (Pulse — Product Development Workspace)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session as DbSession

from app.demo.fixtures import (
    DEMO_CLIENT_NAME,
    DEMO_CONTEXT_FILES,
    DEMO_PROJECT_DESCRIPTION,
    DEMO_PROJECT_NAME,
    DEMO_SHARED_CONTEXT,
    build_pulse_stages,
)
from app.models import AnalysisRun, BriefVersion, Chat, Message, Project, User, new_id, utc_now
from app.version_tracking.capture import capture_project_version


def seed_demo_workspace(db: DbSession, user: User) -> Project:
    """Create the prepopulated Pulse project with 3 chats, analyses, brief versions, and V1–V3 ProjectVersions."""
    base_time = utc_now() - timedelta(hours=3)
    project = Project(
        user_id=user.id,
        name=DEMO_PROJECT_NAME,
        description=DEMO_PROJECT_DESCRIPTION,
        client_name=DEMO_CLIENT_NAME,
        project_type="software",
        shared_context=DEMO_SHARED_CONTEXT,
        shared_context_reviewed=True,
        context_files=list(DEMO_CONTEXT_FILES),
        created_at=base_time,
        updated_at=base_time + timedelta(hours=2),
    )
    db.add(project)
    db.flush()

    stages = build_pulse_stages()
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
        if stage.get("extra_brief"):
            db.add(
                BriefVersion(
                    analysis_run_id=run.id,
                    version=2,
                    content=stage["extra_brief"],
                    created_at=stage_time + timedelta(minutes=10),
                )
            )

        project.requirement_ledger = stage["ledger"]
        db.flush()

        version = capture_project_version(
            db,
            project=project,
            user_id=user.id,
            trigger=stage["trigger"],
            operation_id=f"demo-seed:{project.id}:v{idx + 1}",
            ledger=stage["ledger"],
            source_metadata={
                "demo_seed": True,
                "chat_id": chat.id,
                "analysis_run_id": run.id,
                "stage": idx + 1,
            },
        )
        version.title = stage["version_title"]
        version.description = stage["version_description"]
        version.created_at = stage_time
        db.flush()

    return project
