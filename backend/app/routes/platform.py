import asyncio
import json
import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.analysis.context import build_knowledge, build_knowledge_from_ledger, knowledge_context
from app.analysis.identity import assign_stable_ids
from app.analysis.project_ledger import project_outputs, resolve_project_requirement, update_project_ledger
from app.analysis.semantic_runtime import get_semantic_models
from app.analysis.project_metadata import apply_candidates, resolve_input_type
from app.analysis.gemini_provider import GeminiProvider
from app.config import get_settings
from app.analysis.pipeline import analyze
from app.db import get_db
from app.dependencies import current_user_required, get_analysis_provider
from app.engines.action_brief import generate_action_brief
from app.engines.clarifications import rank_clarifications, rerank_clarifications
from app.engines.contracts import (
    ActionBriefInput, ActionBriefResult,
    ClarificationRankingInput, ClarificationRankingResult, ClarificationWeights,
    TechnologyRecommendationResult, TechnologyWeights,
)
from app.engines.technology import rank_candidates, rerank_candidates
from app.models import AnalysisRun, BriefVersion, Chat, GmailImport, Message, Project, QuickAnalysisToken, User, utc_now
from app.integrations.gmail.oauth import COOKIE, digest
from app.platform_schemas import (
    AnalysisRunRead, AnalysisRunSummary, BriefVersionCreate, BriefVersionRead,
    ProjectRequirementLedgerRead,
    ProjectRequirementResolution,
    ChatCreate, ChatRead, ChatUpdate, MessageRead, ProjectContextRead, ProjectContextUpdate,
    ProjectCreate, ProjectKnowledgeRead, ProjectRead, ProjectUpdate,
    QuickAnalysisRequest, QuickAnalysisResponse,
)
from app.titles import derive_chat_title, refine_title_from_response
from app.schemas import AnalysisResponse, ClarificationQuestion, ClientInput
from app.version_tracking.capture import capture_if_meaningful
from pydantic import BaseModel


class ClarificationRankingRequest(BaseModel):
    questions: list[ClarificationQuestion] | None = None
    weights: ClarificationWeights | None = None


class TechnologyRankRequest(BaseModel):
    weights: TechnologyWeights | None = None
    team_familiarity: dict[str, float] | None = None

def _gmail_project_allowed(db: Session, project_id: str, request: Request) -> bool:
    # Old databases must keep working while the optional migration is not yet applied.
    if not inspect(db.get_bind()).has_table("gmail_imports"):
        return True
    owners = set(db.scalars(select(GmailImport.session_hash).join(Chat, GmailImport.chat_id == Chat.id)
                            .where(Chat.project_id == project_id)))
    if not owners:
        return True
    cookie = request.cookies.get(COOKIE, "")
    return len(cookie) == 64 and digest(cookie) in owners


def _guard_gmail_project(request: Request, db: Session = Depends(get_db)) -> None:
    project_id = request.path_params.get("project_id")
    if project_id and not _gmail_project_allowed(db, project_id, request):
        raise HTTPException(status_code=404, detail="Project not found")


router = APIRouter(
    prefix="/api/v1",
    tags=["platform"],
    dependencies=[Depends(current_user_required), Depends(_guard_gmail_project)],
)
logger = logging.getLogger("briefready.platform")

_UNSCOPED = object()


def _project_analysis_context(project: Project | None) -> str:
    if project is None:
        return ""
    return json.dumps({"shared_context": project.shared_context if project.shared_context_reviewed else "", "client_name": project.client_name,
                       "project_type": project.project_type, "deadline": project.deadline.isoformat() if project.deadline else None})


def require_project(db: Session, project_id: str, user_id: str | object = _UNSCOPED) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if user_id is not _UNSCOPED and (project.user_id is None or project.user_id != user_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def require_chat(db: Session, project_id: str, chat_id: str, user_id: str | object = _UNSCOPED) -> Chat:
    if project_id != "standalone":
        require_project(db, project_id, user_id)
    chat = db.get(Chat, chat_id)
    expected_project_id = None if project_id == "standalone" else project_id
    if chat is None or chat.project_id != expected_project_id:
        raise HTTPException(status_code=404, detail="Chat not found")
    if user_id is not _UNSCOPED:
        # Legacy project chats are authorized through their owner project until backfilled.
        valid_owner = chat.user_id == user_id if expected_project_id is None else chat.user_id in (None, user_id)
        if not valid_owner:
            raise HTTPException(status_code=404, detail="Chat not found")
    return chat


def require_run(db: Session, project_id: str, chat_id: str, run_id: str, user_id: str | object = _UNSCOPED) -> AnalysisRun:
    require_chat(db, project_id, chat_id, user_id)
    run = db.get(AnalysisRun, run_id)
    if run is None or run.chat_id != chat_id:
        raise HTTPException(status_code=404, detail="Analysis run not found")
    return run


@router.post("/projects", response_model=ProjectRead, status_code=201)
def create_project(
    payload: ProjectCreate,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> Project:
    project = Project(user_id=current_user.id, name=payload.name, description=payload.description,
                      client_name=payload.client_name, project_type=payload.project_type,
                      deadline=payload.deadline, shared_context=payload.shared_context,
                      context_files=[item.model_dump() for item in payload.context_files])
    db.add(project)
    db.commit()
    db.refresh(project)
    logger.info("Created project %s", project.id)
    return project


@router.get("/projects", response_model=list[ProjectRead])
def list_projects(
    request: Request,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> list[Project]:
    stmt = select(Project).where(Project.user_id == current_user.id).order_by(Project.created_at.desc())
    return [project for project in db.scalars(stmt) if _gmail_project_allowed(db, project.id, request)]


@router.get("/projects/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> Project:
    return require_project(db, project_id, current_user.id)


@router.patch("/projects/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> Project:
    project = require_project(db, project_id, current_user.id)
    state = dict(project.metadata_state or {})
    for key, value in payload.model_dump(exclude_unset=True).items():
        if key == "rejected_metadata":
            for field in value or []:
                entry = dict(state.get(field) or {})
                entry.pop("suggestion", None)
                entry["locked"] = True
                state[field] = entry
            continue
        if value is None and key not in {"client_name", "deadline"}:
            raise HTTPException(status_code=422, detail=f"{key} cannot be null")
        setattr(project, key, value)
        if key in {"client_name", "project_type", "deadline"}:
            state[key] = {"source": "manual", "locked": True}
    project.metadata_state = state
    project.updated_at = utc_now()
    db.commit()
    db.refresh(project)
    return project


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> None:
    db.delete(require_project(db, project_id, current_user.id))
    db.commit()


@router.get("/projects/{project_id}/context", response_model=ProjectContextRead)
def get_project_context(
    project_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectContextRead:
    project = require_project(db, project_id, current_user.id)
    return ProjectContextRead(project_id=project.id, shared_context=project.shared_context)


@router.get("/projects/{project_id}/requirement-ledger", response_model=ProjectRequirementLedgerRead)
def get_project_requirement_ledger(
    project_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectRequirementLedgerRead:
    project = require_project(db, project_id, current_user.id)
    return ProjectRequirementLedgerRead.model_validate(
        project_outputs(project.id, project.name, project.project_type, project.requirement_ledger or []))


@router.post("/projects/{project_id}/requirement-ledger/{stable_id}/resolve", response_model=ProjectRequirementLedgerRead)
def resolve_project_requirement_review(
    project_id: str,
    stable_id: str,
    payload: ProjectRequirementResolution,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectRequirementLedgerRead:
    project = require_project(db, project_id, current_user.id)
    db.execute(select(Project.id).where(Project.id == project.id).with_for_update()).scalar_one()
    db.refresh(project)
    capture_if_meaningful(db, project, current_user.id, trigger="baseline",
                          operation_id=f"review:{stable_id}:{payload.expected_history_length}:before")
    try:
        project.requirement_ledger = resolve_project_requirement(
            project.requirement_ledger or [], stable_id, payload.decision,
            payload.expected_history_length, current_user.id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Requirement not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    capture_if_meaningful(db, project, current_user.id, trigger="owner_review",
                          operation_id=f"review:{stable_id}:{payload.expected_history_length}:{payload.decision}")
    db.commit()
    return ProjectRequirementLedgerRead.model_validate(
        project_outputs(project.id, project.name, project.project_type, project.requirement_ledger))


@router.put("/projects/{project_id}/context", response_model=ProjectContextRead)
def update_project_context(
    project_id: str,
    payload: ProjectContextUpdate,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectContextRead:
    project = require_project(db, project_id, current_user.id)
    project.shared_context = payload.shared_context
    project.updated_at = utc_now()
    db.commit()
    db.refresh(project)
    return ProjectContextRead(project_id=project.id, shared_context=project.shared_context)


def _collect_project_responses(db: Session, project_id: str) -> list[AnalysisResponse]:
    chat_ids = [chat.id for chat in db.scalars(select(Chat).where(Chat.project_id == project_id))]
    if not chat_ids:
        return []
    runs = db.scalars(
        select(AnalysisRun).where(AnalysisRun.chat_id.in_(chat_ids)).order_by(AnalysisRun.created_at)
    )
    return [AnalysisResponse.model_validate(run.response_json) for run in runs]


async def _save_project_requirement_ledger(project: Project, response: AnalysisResponse) -> AnalysisResponse:
    settings = get_settings()
    embedder, nli = get_semantic_models(settings)
    try:
        snapshot, warnings, remap = await asyncio.wait_for(
            update_project_ledger(project.requirement_ledger or [], response, embedder, nli,
                                  min(4.0, settings.semantic_deadline_seconds)), 5.0)
    except Exception:
        # Local semantic inference must not drop the incoming requirement or
        # fail the project save. Conservative reconciliation leaves changes for review.
        snapshot, warnings, remap = await update_project_ledger(project.requirement_ledger or [], response)
        warnings.append("Project semantic reconciliation was unavailable; possible changes need review.")
    project.requirement_ledger = snapshot
    requirements = [req.model_copy(update={"stable_id": remap.get(req.id, req.stable_id)})
                    for req in response.requirements]
    return response.model_copy(update={
        "requirements": requirements,
        "warnings": list(dict.fromkeys([*response.warnings, *warnings])),
        "analysis_status": "degraded" if warnings and response.analysis_status == "complete" else response.analysis_status,
    })


def _chat_knowledge(db: Session, chat_id: str):
    runs = list(db.scalars(select(AnalysisRun).where(AnalysisRun.chat_id == chat_id).order_by(AnalysisRun.created_at)))
    latest_brief = ""
    if runs:
        version = db.scalars(select(BriefVersion).where(BriefVersion.analysis_run_id == runs[-1].id)
                             .order_by(BriefVersion.version.desc())).first()
        latest_brief = version.content if version else ""
    return build_knowledge([AnalysisResponse.model_validate(run.response_json) for run in runs], "", latest_brief)


def _latest_brief_markdown(db: Session, project_id: str) -> str:
    chat_ids = [chat.id for chat in db.scalars(select(Chat).where(Chat.project_id == project_id))]
    if not chat_ids:
        return ""
    run = db.scalars(
        select(AnalysisRun).where(AnalysisRun.chat_id.in_(chat_ids)).order_by(AnalysisRun.created_at.desc())
    ).first()
    if run is None:
        return ""
    version = db.scalars(
        select(BriefVersion).where(BriefVersion.analysis_run_id == run.id).order_by(BriefVersion.version.desc())
    ).first()
    return version.content if version else ""


@router.get("/projects/{project_id}/knowledge", response_model=ProjectKnowledgeRead)
def get_project_knowledge(
    project_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ProjectKnowledgeRead:
    project = require_project(db, project_id, current_user.id)
    previous = _collect_project_responses(db, project_id)
    brief = _latest_brief_markdown(db, project_id)
    knowledge = (build_knowledge_from_ledger(project.requirement_ledger, project.shared_context, brief,
                                             project.shared_context_reviewed) if project.requirement_ledger else
                 build_knowledge(previous, project.shared_context, brief))
    return ProjectKnowledgeRead(
        project_id=project.id,
        shared_context=knowledge.shared_context,
        confirmed_requirements=[req.model_dump(mode="json") for req in knowledge.confirmed_requirements],
        unresolved_requirements=[req.model_dump(mode="json") for req in knowledge.unresolved_requirements],
        open_questions=[question.model_dump(mode="json") for question in knowledge.open_questions],
        latest_brief_markdown=knowledge.latest_brief_markdown,
    )


@router.post("/projects/{project_id}/chats", response_model=ChatRead, status_code=201)
def create_chat(
    project_id: str,
    payload: ChatCreate,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> Chat:
    require_project(db, project_id, current_user.id)
    chat = Chat(project_id=project_id, user_id=current_user.id, title=payload.title)
    db.add(chat)
    db.commit()
    db.refresh(chat)
    logger.info("Created chat %s in project %s", chat.id, project_id)
    return chat


@router.get("/projects/{project_id}/chats", response_model=list[ChatRead])
def list_chats(
    project_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> list[Chat]:
    require_project(db, project_id, current_user.id)
    return list(db.scalars(select(Chat).where(Chat.project_id == project_id).order_by(Chat.created_at.desc())))


@router.get("/chats", response_model=list[ChatRead])
def list_all_chats(
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> list[Chat]:
    return list(db.scalars(select(Chat).where(Chat.user_id == current_user.id).order_by(Chat.updated_at.desc())))


@router.get("/projects/{project_id}/chats/{chat_id}", response_model=ChatRead)
def get_chat(
    project_id: str,
    chat_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> Chat:
    return require_chat(db, project_id, chat_id, current_user.id)


@router.patch("/projects/{project_id}/chats/{chat_id}", response_model=ChatRead)
def update_chat(
    project_id: str,
    chat_id: str,
    payload: ChatUpdate,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> Chat:
    chat = require_chat(db, project_id, chat_id, current_user.id)
    chat.title = payload.title
    chat.updated_at = utc_now()
    db.commit()
    db.refresh(chat)
    return chat


@router.delete("/projects/{project_id}/chats/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat(
    project_id: str,
    chat_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> None:
    chat = require_chat(db, project_id, chat_id, current_user.id)
    chat_title = chat.title
    is_project_chat = project_id != "standalone"
    project = require_project(db, project_id, current_user.id) if is_project_chat else None
    db.delete(chat)
    db.flush()

    if project is not None:
        remaining_runs = db.scalars(
            select(AnalysisRun)
            .where(AnalysisRun.project_id == project_id)
            .order_by(AnalysisRun.created_at.asc())
        ).all()
        ledger: list[dict] = []
        for run in remaining_runs:
            if run.result_json:
                response_obj = AnalysisResponse.model_validate(run.result_json)
                ledger, _, _ = await update_project_ledger(ledger, response_obj)
        project.requirement_ledger = ledger
        project.updated_at = utc_now()
        capture_if_meaningful(
            db,
            project,
            current_user.id,
            trigger="chat_deleted",
            change_summary=f"Deleted chat: {chat_title}",
        )

    db.commit()


@router.get("/projects/{project_id}/chats/{chat_id}/messages", response_model=list[MessageRead])
def list_messages(
    project_id: str,
    chat_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> list[Message]:
    require_chat(db, project_id, chat_id, current_user.id)
    return list(db.scalars(select(Message).where(Message.chat_id == chat_id).order_by(Message.created_at, Message.id)))


@router.post("/analyses/quick", response_model=QuickAnalysisResponse, status_code=201)
async def quick_analysis(
    payload: QuickAnalysisRequest,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
    provider: GeminiProvider = Depends(get_analysis_provider),
) -> QuickAnalysisResponse:
    if not payload.input.text.strip():
        raise HTTPException(status_code=422, detail="Client request cannot be blank")

    existing_token = db.scalar(
        select(QuickAnalysisToken).where(
            QuickAnalysisToken.user_id == current_user.id,
            QuickAnalysisToken.token == payload.request_token,
        )
    )
    if existing_token is not None:
        run = db.get(AnalysisRun, existing_token.run_id)
        if run is not None:
            return QuickAnalysisResponse(
                project_id=existing_token.project_id,
                chat_id=existing_token.chat_id,
                created_project=False,
                created_chat=False,
                run=AnalysisRunRead(
                    id=run.id,
                    chat_id=run.chat_id,
                    source_message_id=run.source_message_id,
                    created_at=run.created_at,
                    response=run.response_json,
                ),
            )

    project = require_project(db, payload.project_id, current_user.id) if payload.project_id else None

    created_chat = False
    if payload.chat_id is None:
        chat = None
        created_chat = True
    else:
        chat = require_chat(db, project.id if project else "standalone", payload.chat_id, current_user.id)

    analysis_input = resolve_input_type(payload.input)
    context = _project_analysis_context(project)
    previous = _collect_project_responses(db, project.id) if project else []
    if project and (previous or project.shared_context):
        knowledge = (build_knowledge_from_ledger(project.requirement_ledger, project.shared_context,
                                                  _latest_brief_markdown(db, project.id), project.shared_context_reviewed)
                     if project.requirement_ledger else
                     build_knowledge(previous, project.shared_context, _latest_brief_markdown(db, project.id)))
        context += "\nPrior project knowledge:\n" + knowledge_context(knowledge)
    elif not project and payload.chat_id:
        context += "\nPrior chat knowledge:\n" + knowledge_context(_chat_knowledge(db, chat.id))
    user_ref = current_user.id
    project_ref = project.id if project else None
    chat_ref = chat.id if chat else None
    db.rollback()  # Release the read transaction during remote inference.
    response = await analyze(analysis_input, provider, context, cache_scope=f"{user_ref}:{project_ref or chat_ref or payload.request_token}")
    response = assign_stable_ids(response, previous, project_ref or chat_ref or payload.request_token)
    project = require_project(db, project_ref, user_ref) if project_ref else None
    if project:
        db.execute(select(Project.id).where(Project.id == project.id).with_for_update()).scalar_one()
        db.refresh(project)
        capture_if_meaningful(db, project, user_ref, trigger="baseline",
                              operation_id=f"analysis:{response.analysis_id}:before")
        response = await _save_project_requirement_ledger(project, response)
    if created_chat:
        chat = Chat(project_id=project_ref, user_id=user_ref, title=derive_chat_title(payload.input.text))
        db.add(chat)
        db.flush()
    else:
        chat = require_chat(db, project_ref or "standalone", chat_ref, user_ref)
    metadata_response = response

    message = Message(chat_id=chat.id, role="client", content=payload.input.text)
    db.add(message)
    db.flush()
    run = AnalysisRun(
        id=response.analysis_id,
        chat_id=chat.id,
        source_message_id=message.id,
        input_json=analysis_input.model_dump(mode="json"),
        response_json=response.model_dump(mode="json"),
    )
    db.add(run)
    db.flush()
    db.add(BriefVersion(analysis_run_id=run.id, version=1, content=response.brief_markdown))
    if project:
        apply_candidates(project, metadata_response, run.id)
        capture_if_meaningful(db, project, user_ref,
                              trigger="initial_analysis" if not previous else "project_analysis",
                              operation_id=run.id, source_metadata={"analysis_run_id": run.id, "chat_id": chat.id})
    chat.updated_at = utc_now()

    # Use the title generated during extraction for newly created items.
    refined = refine_title_from_response(response.model_dump(mode="json"))
    if refined:
        if created_chat and chat.title == derive_chat_title(payload.input.text):
            chat.title = refined[:120]

    db.add(
        QuickAnalysisToken(
            user_id=current_user.id,
            token=payload.request_token,
            project_id=project.id if project else None,
            chat_id=chat.id,
            run_id=run.id,
        )
    )
    # Opportunistic GC: drop this user's tokens older than 24h.
    stale_cutoff = utc_now() - timedelta(hours=24)
    db.execute(
        QuickAnalysisToken.__table__.delete().where(
            QuickAnalysisToken.user_id == current_user.id,
            QuickAnalysisToken.created_at < stale_cutoff,
        )
    )
    db.commit()
    db.refresh(run)
    logger.info(
        "Quick analysis %s in chat %s (new_project=%s, new_chat=%s)",
        run.id,
        chat.id,
        False,
        created_chat,
    )
    return QuickAnalysisResponse(
        project_id=project.id if project else None,
        chat_id=chat.id,
        created_project=False,
        created_chat=created_chat,
        run=AnalysisRunRead(
            id=run.id,
            chat_id=run.chat_id,
            source_message_id=run.source_message_id,
            created_at=run.created_at,
            response=response,
        ),
    )


@router.post("/projects/{project_id}/chats/{chat_id}/analyses", response_model=AnalysisRunRead, status_code=201)
async def create_analysis(
    project_id: str,
    chat_id: str,
    payload: ClientInput,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
    provider: GeminiProvider = Depends(get_analysis_provider),
) -> AnalysisRunRead:
    chat = require_chat(db, project_id, chat_id, current_user.id)
    project = require_project(db, project_id, current_user.id) if project_id != "standalone" else None
    if not payload.text.strip():
        raise HTTPException(status_code=422, detail="Client request cannot be blank")
    analysis_input = resolve_input_type(payload)
    context = _project_analysis_context(project)
    previous = (_collect_project_responses(db, project_id) if project else
                [AnalysisResponse.model_validate(run.response_json) for run in db.scalars(
                    select(AnalysisRun).where(AnalysisRun.chat_id == chat_id).order_by(AnalysisRun.created_at)
                )])
    if project and (previous or project.shared_context):
        knowledge = (build_knowledge_from_ledger(project.requirement_ledger, project.shared_context,
                                                  _latest_brief_markdown(db, project_id), project.shared_context_reviewed)
                     if project.requirement_ledger else
                     build_knowledge(previous, project.shared_context, _latest_brief_markdown(db, project_id)))
        context += "\nPrior project knowledge:\n" + knowledge_context(knowledge)
    elif not project:
        context += "\nPrior chat knowledge:\n" + knowledge_context(_chat_knowledge(db, chat_id))
    user_ref = current_user.id
    db.rollback()  # Release the read transaction during remote inference.
    response = await analyze(analysis_input, provider, context, cache_scope=f"{user_ref}:{project_id}:{chat_id}")
    response = assign_stable_ids(response, previous, project_id if project else chat_id)
    chat = require_chat(db, project_id, chat_id, user_ref)
    project = require_project(db, project_id, user_ref) if project_id != "standalone" else None
    if project:
        db.execute(select(Project.id).where(Project.id == project.id).with_for_update()).scalar_one()
        db.refresh(project)
        capture_if_meaningful(db, project, user_ref, trigger="baseline",
                              operation_id=f"analysis:{response.analysis_id}:before")
        response = await _save_project_requirement_ledger(project, response)
    metadata_response = response
    message = Message(chat_id=chat_id, role="client", content=payload.text)
    db.add(message)
    db.flush()
    run = AnalysisRun(
        id=response.analysis_id, chat_id=chat_id, source_message_id=message.id,
        input_json=analysis_input.model_dump(mode="json"), response_json=response.model_dump(mode="json"),
    )
    db.add(run)
    db.flush()
    db.add(BriefVersion(analysis_run_id=run.id, version=1, content=response.brief_markdown))
    if project:
        apply_candidates(project, metadata_response, run.id)
        capture_if_meaningful(db, project, user_ref,
                              trigger="initial_analysis" if not previous else "project_analysis",
                              operation_id=run.id, source_metadata={"analysis_run_id": run.id, "chat_id": chat.id})
    if chat.title == "New chat" and not db.scalar(select(AnalysisRun.id).where(AnalysisRun.chat_id == chat_id, AnalysisRun.id != run.id)):
        chat.title = response.chat_title[:120]
    chat.updated_at = utc_now()
    db.commit()
    db.refresh(run)
    logger.info("Created analysis %s in chat %s", run.id, chat_id)
    return AnalysisRunRead(id=run.id, chat_id=run.chat_id, source_message_id=run.source_message_id, created_at=run.created_at, response=response)


@router.get("/projects/{project_id}/chats/{chat_id}/analyses", response_model=list[AnalysisRunSummary])
def list_analyses(
    project_id: str,
    chat_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> list[AnalysisRunSummary]:
    require_chat(db, project_id, chat_id, current_user.id)
    runs = db.scalars(select(AnalysisRun).where(AnalysisRun.chat_id == chat_id).order_by(AnalysisRun.created_at.desc()))
    return [AnalysisRunSummary(id=run.id, chat_id=run.chat_id, source_message_id=run.source_message_id, created_at=run.created_at, input_preview=run.input_json["text"][:160]) for run in runs]


@router.get("/projects/{project_id}/chats/{chat_id}/analyses/{run_id}", response_model=AnalysisRunRead)
def get_analysis(
    project_id: str,
    chat_id: str,
    run_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> AnalysisRunRead:
    run = require_run(db, project_id, chat_id, run_id, current_user.id)
    return AnalysisRunRead(id=run.id, chat_id=run.chat_id, source_message_id=run.source_message_id, created_at=run.created_at, response=run.response_json)


@router.get("/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/brief-versions", response_model=list[BriefVersionRead])
def list_brief_versions(
    project_id: str,
    chat_id: str,
    run_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> list[BriefVersion]:
    require_run(db, project_id, chat_id, run_id, current_user.id)
    return list(db.scalars(select(BriefVersion).where(BriefVersion.analysis_run_id == run_id).order_by(BriefVersion.version.desc())))


@router.post(
    "/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/clarifications/rank",
    response_model=ClarificationRankingResult,
)
def rank_run_clarifications(
    project_id: str,
    chat_id: str,
    run_id: str,
    payload: ClarificationRankingRequest,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ClarificationRankingResult:
    run = require_run(db, project_id, chat_id, run_id, current_user.id)
    response = AnalysisResponse.model_validate(run.response_json)
    questions = payload.questions if payload.questions is not None else response.questions
    weights = payload.weights or ClarificationWeights()
    return rerank_clarifications(questions, response.requirements, weights, source_text=response.input.text)


@router.get(
    "/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/action-brief",
    response_model=ActionBriefResult,
)
def get_run_action_brief(
    project_id: str,
    chat_id: str,
    run_id: str,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> ActionBriefResult:
    run = require_run(db, project_id, chat_id, run_id, current_user.id)
    response = AnalysisResponse.model_validate(run.response_json)
    clarification_ids = [question.id for question in response.questions if question.blocking]
    # Reuse saved tasks when the analysis run already produced them, so GET does
    # not silently regenerate work the pipeline already did.
    return generate_action_brief(ActionBriefInput(
        requirements=response.requirements,
        candidate_tasks=response.tasks,
        clarification_question_ids=clarification_ids,
    ))


@router.post(
    "/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/technology/rank",
    response_model=TechnologyRecommendationResult,
)
def rank_run_technology(
    project_id: str,
    chat_id: str,
    run_id: str,
    payload: TechnologyRankRequest,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> TechnologyRecommendationResult:
    from app.engines.contracts import TechnologyRecommendationInput

    run = require_run(db, project_id, chat_id, run_id, current_user.id)
    response = AnalysisResponse.model_validate(run.response_json)
    weights = payload.weights or TechnologyWeights()
    team_familiarity = payload.team_familiarity or {}
    if response.stack_candidates:
        return rerank_candidates(response.stack_candidates, weights, team_familiarity)
    return rank_candidates(TechnologyRecommendationInput(
        project_type=response.input.project_type, requirements=response.requirements,
        weights=weights, team_familiarity=team_familiarity,
    ))


@router.post("/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/brief-versions", response_model=BriefVersionRead, status_code=201)
def save_brief_version(
    project_id: str,
    chat_id: str,
    run_id: str,
    payload: BriefVersionCreate,
    current_user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
) -> BriefVersion:
    require_run(db, project_id, chat_id, run_id, current_user.id)
    # Serialize concurrent saves for this run on PostgreSQL before checking the version.
    db.execute(select(AnalysisRun.id).where(AnalysisRun.id == run_id).with_for_update()).scalar_one()
    latest = db.scalar(select(func.max(BriefVersion.version)).where(BriefVersion.analysis_run_id == run_id))
    if latest != payload.base_version:
        raise HTTPException(status_code=409, detail="Brief has a newer version; reload before saving")
    version = BriefVersion(analysis_run_id=run_id, version=latest + 1, content=payload.content)
    db.add(version)
    db.commit()
    db.refresh(version)
    logger.info("Saved brief version %s for analysis %s", version.version, run_id)
    return version
