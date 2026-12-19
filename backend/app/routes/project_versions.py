from collections import OrderedDict
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.auth import current_user_required
from app.analysis.semantic_runtime import get_semantic_models
from app.config import get_settings
from app.db import get_db
from app.models import ProjectVersion, User, new_id
from app.project_versions import (
    ProjectVersionConflict, ProjectVersionDetail, ProjectVersionHistory, ProjectVersionMetadata,
    RESERVED_SNAPSHOT_FORMATS, SnapshotCreateRequest, SnapshotValidationError,
    create_project_version as create_project_version_service, to_detail,
)
from app.routes.platform import _guard_gmail_project, require_project
from app.version_tracking.capture import capture_if_meaningful, trusted_canonical_version
from app.version_tracking.comparison import compare_versions
from app.version_tracking.contracts import ChangeType, VersionComparison

router = APIRouter(
    prefix="/api/v1/projects/{project_id}/versions",
    tags=["project versions"],
    dependencies=[Depends(current_user_required), Depends(_guard_gmail_project)],
)

_comparison_cache: OrderedDict[tuple, VersionComparison] = OrderedDict()
_comparison_cache_lock = Lock()
_comparison_cache_max = 16


class CompareVersionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_version_id: str = Field(min_length=1, max_length=64)
    target_version_id: str = Field(min_length=1, max_length=64)
    include_graph: bool = True
    graph_change_types: list[ChangeType] | None = None


@router.post("/canonical-checkpoint", response_model=ProjectVersionDetail, status_code=201)
def create_canonical_checkpoint(
    project_id: str,
    response: Response,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectVersionDetail:
    project = require_project(db, project_id, current_user.id)
    try:
        version = capture_if_meaningful(db, project, current_user.id, trigger="checkpoint", operation_id=new_id())
        if version is None:
            version = db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == project_id,
                                                              ProjectVersion.snapshot_format == "project_requirement_ledger")
                                .order_by(ProjectVersion.version_number.desc()))
            if version is None or not trusted_canonical_version(version):
                raise HTTPException(status_code=409, detail="Project has no meaningful canonical scope to capture")
            response.status_code = 200
            return to_detail(version)
        db.commit()
        db.refresh(version)
        return to_detail(version)
    except (SnapshotValidationError, ValueError) as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ProjectVersionConflict as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _metadata(version: ProjectVersion) -> ProjectVersionMetadata:
    return ProjectVersionMetadata.model_validate(version)


@router.post("/compare", response_model=VersionComparison)
async def compare_project_versions(
    project_id: str,
    payload: CompareVersionsRequest,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> VersionComparison:
    require_project(db, project_id, current_user.id)
    versions = list(db.scalars(select(ProjectVersion).where(
        ProjectVersion.project_id == project_id,
        ProjectVersion.id.in_({payload.base_version_id, payload.target_version_id}))))
    by_id = {version.id: version for version in versions}
    if payload.base_version_id not in by_id or payload.target_version_id not in by_id:
        raise HTTPException(status_code=404, detail="Project version not found")
    base, target = by_id[payload.base_version_id], by_id[payload.target_version_id]
    settings = get_settings()
    cache_key = (project_id, base.id, base.content_digest, target.id, target.content_digest,
                 "v1", settings.semantic_mode, settings.embedding_model_id, settings.nli_model_id,
                 settings.version_match_similarity_threshold, settings.version_conflict_similarity_threshold,
                 settings.version_conflict_nli_threshold, settings.semantic_top_k,
                 settings.semantic_entailment_threshold, payload.include_graph,
                 tuple(sorted(set(payload.graph_change_types))) if payload.graph_change_types else None)
    with _comparison_cache_lock:
        cached = _comparison_cache.get(cache_key)
        if cached is not None:
            _comparison_cache.move_to_end(cache_key)
            return cached.model_copy(deep=True)
    embedder, nli = get_semantic_models(settings)
    try:
        result = await compare_versions(base, target, embedder=embedder, nli=nli,
                                        deadline=settings.semantic_deadline_seconds,
                                        include_graph=payload.include_graph,
                                        match_similarity_threshold=settings.version_match_similarity_threshold,
                                        conflict_similarity_threshold=settings.version_conflict_similarity_threshold,
                                        conflict_nli_threshold=settings.version_conflict_nli_threshold,
                                        top_k=settings.semantic_top_k,
                                        entailment_threshold=settings.semantic_entailment_threshold,
                                        graph_change_types=set(payload.graph_change_types) if payload.graph_change_types else None)
    except (SnapshotValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result.comparison_status == "complete":
        with _comparison_cache_lock:
            _comparison_cache[cache_key] = result.model_copy(deep=True)
            _comparison_cache.move_to_end(cache_key)
            while len(_comparison_cache) > _comparison_cache_max:
                _comparison_cache.popitem(last=False)
    return result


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
