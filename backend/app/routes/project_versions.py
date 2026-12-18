from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.auth import current_user_required
from app.db import get_db
from app.models import ProjectVersion, User
from app.project_versions import (
    ProjectVersionConflict, ProjectVersionDetail, ProjectVersionHistory, ProjectVersionMetadata,
    SnapshotCreateRequest, create_project_version as create_project_version_service, to_detail,
)
from app.routes.platform import _guard_gmail_project, require_project
from app.version_tracking.contracts import RESERVED_SNAPSHOT_FORMATS

router = APIRouter(
    prefix="/api/v1/projects/{project_id}/versions",
    tags=["project versions"],
    dependencies=[Depends(current_user_required), Depends(_guard_gmail_project)],
)


def _metadata(version: ProjectVersion) -> ProjectVersionMetadata:
    return ProjectVersionMetadata.model_validate(version)


@router.post("", response_model=ProjectVersionDetail, status_code=201)
def create_project_version(
    project_id: str,
    payload: SnapshotCreateRequest,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectVersionDetail:
    if payload.snapshot_format in RESERVED_SNAPSHOT_FORMATS:
        raise HTTPException(
            status_code=422,
            detail=f"snapshot_format '{payload.snapshot_format}' is reserved for server-captured canonical snapshots",
        )
    try:
        version = create_project_version_service(db, current_user, project_id, payload)
    except LookupError:
        raise HTTPException(status_code=404, detail="Project not found")
    except ProjectVersionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return to_detail(version)


@router.get("", response_model=ProjectVersionHistory)
def list_project_versions(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    before_version: int | None = Query(default=None, gt=0),
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectVersionHistory:
    require_project(db, project_id, current_user.id)
    query = select(ProjectVersion).options(
        load_only(ProjectVersion.id, ProjectVersion.project_id, ProjectVersion.created_by_user_id,
                  ProjectVersion.version_number, ProjectVersion.title, ProjectVersion.description,
                  ProjectVersion.snapshot_format, ProjectVersion.schema_version,
                  ProjectVersion.content_digest, ProjectVersion.created_at)
    ).where(ProjectVersion.project_id == project_id)
    if before_version is not None:
        query = query.where(ProjectVersion.version_number < before_version)
    versions = list(db.scalars(query.order_by(ProjectVersion.version_number.desc()).limit(limit + 1)))
    next_before = versions[limit - 1].version_number if len(versions) > limit else None
    return ProjectVersionHistory(items=[_metadata(item) for item in versions[:limit]], next_before_version=next_before)


@router.get("/latest", response_model=ProjectVersionDetail)
def latest_project_version(
    project_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectVersionDetail:
    require_project(db, project_id, current_user.id)
    version = db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == project_id).order_by(ProjectVersion.version_number.desc()))
    if version is None:
        raise HTTPException(status_code=404, detail="Project has no versions")
    return to_detail(version)


@router.get("/{version_id}", response_model=ProjectVersionDetail)
def get_project_version(
    project_id: str,
    version_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectVersionDetail:
    require_project(db, project_id, current_user.id)
    version = db.scalar(select(ProjectVersion).where(ProjectVersion.id == version_id, ProjectVersion.project_id == project_id))
    if version is None:
        raise HTTPException(status_code=404, detail="Project version not found")
    return to_detail(version)
