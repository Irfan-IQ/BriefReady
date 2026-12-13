"""On-demand bridge to the existing analysis and project persistence contracts."""

import hashlib
from email.message import EmailMessage
from email.utils import parseaddr
import base64
import re

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.context import build_knowledge, knowledge_context
from app.analysis.gemini_provider import GeminiProvider
from app.analysis.pipeline import analyze
from app.analysis.project_metadata import apply_candidates, resolve_input_type
from app.config import Settings
from app.integrations.gmail.client import api_request, get_message, get_thread
from app.integrations.gmail.exceptions import gmail_error
from app.integrations.gmail.normalizer import analysis_text
from app.integrations.gmail.oauth import session_hash
from app.integrations.gmail.schemas import ImportRequest, ImportResponse, ReplyPreview, ReplyPreviewRequest, DraftCreateRequest, DraftResponse
from app.models import AnalysisRun, BriefVersion, GmailConnection, GmailDraft, GmailImport, Message, utc_now
from app.platform_schemas import AnalysisRunRead
from app.routes.platform import require_chat, require_project, _collect_project_responses, _latest_brief_markdown, _project_analysis_context
from app.schemas import AnalysisResponse, ClientInput, RequirementStatus


def _run_read(run: AnalysisRun) -> AnalysisRunRead:
    return AnalysisRunRead(id=run.id, chat_id=run.chat_id, source_message_id=run.source_message_id,
                           created_at=run.created_at, response=run.response_json)


async def import_source(request: Request, db: Session, settings: Settings, provider: GeminiProvider,
                        payload: ImportRequest) -> ImportResponse:
    chat = require_chat(db, payload.project_id, payload.chat_id)
    project = require_project(db, payload.project_id)
    owner = session_hash(request)
    source_key = f"{payload.source_type}:{payload.source_id}"
    imported = db.scalar(select(GmailImport).where(GmailImport.session_hash == owner,
                                                  GmailImport.chat_id == chat.id,
                                                  GmailImport.source_key == source_key))
    if imported and not payload.reanalyze:
        run = db.get(AnalysisRun, imported.latest_analysis_run_id)
        return ImportResponse(imported=False, source_key=source_key, source_metadata=imported.source_metadata,
                              analysis=_run_read(run))
    if imported:
        source_message = db.get(Message, imported.source_message_id)
        original_text = source_message.content
        metadata = imported.source_metadata
    else:
        messages = ([await get_message(request, db, settings, payload.source_id)] if payload.source_type == "message"
                    else (await get_thread(request, db, settings, payload.source_id)).messages)
        if not messages:
            raise gmail_error(422, "gmail_empty_source", "The selected email has no messages")
        original_text, message_metadata = analysis_text(messages)
        if not original_text.strip():
            raise gmail_error(422, "gmail_empty_source", "The selected email has no readable text")
        account = db.get(GmailConnection, owner)
        reply_anchor = next((item for item in reversed(messages)
                             if account is None or item.sender_email.casefold() != account.email.casefold()), messages[-1])
        metadata = {"source_type": "gmail", "selection": payload.source_type,
                    "gmail_message_id": reply_anchor.id, "gmail_thread_id": reply_anchor.thread_id,
                    "messages": message_metadata}
    project_type = payload.project_type
    if project_type == "unknown" and re.search(r"\b(?:website|web app|mobile app|software|web platform|dashboard)\b", original_text, re.I):
        project_type = "software"
    client_input = resolve_input_type(ClientInput(text=original_text, source_id=source_key, project_type=project_type))
    context = _project_analysis_context(project)
    previous = _collect_project_responses(db, project.id)
    if previous:
        context += "\nPrior project knowledge:\n" + knowledge_context(build_knowledge(previous, project.shared_context, _latest_brief_markdown(db, project.id)))
    response = await analyze(client_input, provider, context)
    metadata_response = response
    if imported:
        source_message = db.get(Message, imported.source_message_id)
    else:
        source_message = Message(chat_id=chat.id, role="client", content=original_text)
        db.add(source_message)
        db.flush()
    run = AnalysisRun(id=response.analysis_id, chat_id=chat.id, source_message_id=source_message.id,
                      input_json=client_input.model_dump(mode="json"), response_json=response.model_dump(mode="json"))
    db.add(run)
    db.flush()
    db.add(BriefVersion(analysis_run_id=run.id, version=1, content=response.brief_markdown))
    apply_candidates(project, metadata_response, run.id)
    if chat.title == "New chat" and not db.scalar(select(AnalysisRun.id).where(AnalysisRun.chat_id == chat.id, AnalysisRun.id != run.id)):
        chat.title = response.chat_title[:120]
    if imported:
        imported.latest_analysis_run_id = run.id
    else:
        db.add(GmailImport(session_hash=owner, chat_id=chat.id, source_key=source_key,
                           source_message_id=source_message.id, latest_analysis_run_id=run.id,
                           source_metadata=metadata))
    chat.updated_at = utc_now()
    db.commit()
    db.refresh(run)
    return ImportResponse(imported=True, source_key=source_key, source_metadata=metadata, analysis=_run_read(run))


def _reply_context(request: Request, db: Session, payload: ReplyPreviewRequest):
    require_chat(db, payload.project_id, payload.chat_id)
    run = db.get(AnalysisRun, payload.analysis_id)
    if run is None or run.chat_id != payload.chat_id:
        raise gmail_error(404, "analysis_not_found", "Analysis run not found")
    source = db.scalar(select(GmailImport).where(GmailImport.session_hash == session_hash(request),
                                                GmailImport.chat_id == payload.chat_id,
                                                GmailImport.latest_analysis_run_id == run.id))
    if source is None:
        raise gmail_error(404, "gmail_import_not_found", "No Gmail import belongs to this analysis and session")
    return run, source


async def preview_reply(request: Request, db: Session, settings: Settings, payload: ReplyPreviewRequest) -> ReplyPreview:
    run, source = _reply_context(request, db, payload)
    response = AnalysisResponse.model_validate(run.response_json)
    message_id = source.source_metadata["gmail_message_id"]
    original = await get_message(request, db, settings, message_id)
    recipient = parseaddr(original.reply_to or original.sender_email)[1]
    if not recipient or "\n" in recipient or "\r" in recipient:
        raise gmail_error(422, "gmail_invalid_recipient", "Original sender has no valid reply address")
    unresolved_ids = {item.id for item in response.requirements if item.status in {RequirementStatus.UNCLEAR, RequirementStatus.MISSING}}
    questions = [q for q in response.questions if any(i in unresolved_ids for i in q.requirement_ids)]
    questions.sort(key=lambda q: (q.priority, not q.blocking, q.id))
    body = "Thanks for sharing your request. To prepare an accurate project brief, could you clarify:\n\n"
    body += "\n".join(f"{index}. {q.question}" for index, q in enumerate(questions, 1)) if questions else "I have the details needed for the current brief."
    body += "\n\nThanks,\nBriefReady"
    subject = original.subject if original.subject.lower().startswith("re:") else "Re: " + original.subject
    return ReplyPreview(recipient=recipient, subject=subject, body=body,
                        original_message_id=message_id, thread_id=original.thread_id,
                        project_id=payload.project_id, analysis_id=run.id,
                        question_ids=[q.id for q in questions])


def _mime_reply(preview: ReplyPreview, original) -> str:
    if "\r" in preview.recipient or "\n" in preview.recipient or parseaddr(preview.recipient)[1] != preview.recipient:
        raise gmail_error(422, "gmail_invalid_recipient", "Invalid reply recipient")
    if "\r" in preview.subject or "\n" in preview.subject:
        raise gmail_error(422, "gmail_invalid_subject", "Invalid reply subject")
    message = EmailMessage()
    message["To"] = preview.recipient
    message["Subject"] = preview.subject
    if original.message_id_header and "\r" not in original.message_id_header and "\n" not in original.message_id_header:
        message["In-Reply-To"] = original.message_id_header
        references = original.references_header or ""
        if "\r" not in references and "\n" not in references:
            message["References"] = (references + " " if references else "") + original.message_id_header
    message.set_content(preview.body)
    return base64.urlsafe_b64encode(message.as_bytes()).decode().rstrip("=")


def _validate_reply_target(preview: ReplyPreview, original) -> None:
    expected_recipient = parseaddr(original.reply_to or original.sender_email)[1]
    expected_subject = original.subject if original.subject.lower().startswith("re:") else "Re: " + original.subject
    if preview.recipient != expected_recipient or preview.subject != expected_subject:
        raise gmail_error(422, "gmail_reply_target_mismatch", "Reply recipient or subject differs from the original conversation")


async def create_draft(request: Request, db: Session, settings: Settings, payload: DraftCreateRequest) -> DraftResponse:
    run = db.get(AnalysisRun, payload.analysis_id)
    if run is None:
        raise gmail_error(404, "analysis_not_found", "Analysis run not found")
    source = db.scalar(select(GmailImport).where(GmailImport.session_hash == session_hash(request),
                                                GmailImport.latest_analysis_run_id == run.id,
                                                GmailImport.chat_id == run.chat_id))
    if source is None or source.source_metadata["gmail_message_id"] != payload.original_message_id or source.source_metadata["gmail_thread_id"] != payload.thread_id:
        raise gmail_error(403, "gmail_draft_forbidden", "Draft source does not belong to this session")
    require_chat(db, payload.project_id, run.chat_id)
    body_hash = hashlib.sha256(payload.model_dump_json(exclude={"idempotency_key"}).encode()).hexdigest()
    existing = db.scalar(select(GmailDraft).where(GmailDraft.session_hash == session_hash(request),
                                                 GmailDraft.idempotency_key == payload.idempotency_key))
    if existing:
        if existing.body_hash != body_hash:
            raise gmail_error(409, "gmail_idempotency_conflict", "This idempotency key was used for a different draft")
        return DraftResponse(draft_id=existing.gmail_draft_id, created=False)
    original = await get_message(request, db, settings, payload.original_message_id)
    _validate_reply_target(payload, original)
    data = await api_request(request, db, settings, "POST", "/drafts",
                             json={"message": {"threadId": payload.thread_id, "raw": _mime_reply(payload, original)}})
    draft_id = data.get("id")
    if not draft_id:
        raise gmail_error(502, "gmail_api_error", "Gmail did not return a draft identifier")
    db.add(GmailDraft(session_hash=session_hash(request), analysis_run_id=run.id,
                      idempotency_key=payload.idempotency_key, gmail_draft_id=draft_id, body_hash=body_hash))
    db.commit()
    return DraftResponse(draft_id=draft_id, created=True)


async def update_draft(request: Request, db: Session, settings: Settings, draft_id: str, payload: ReplyPreview) -> DraftResponse:
    draft = db.scalar(select(GmailDraft).where(GmailDraft.session_hash == session_hash(request),
                                              GmailDraft.gmail_draft_id == draft_id,
                                              GmailDraft.analysis_run_id == payload.analysis_id))
    if draft is None:
        raise gmail_error(404, "gmail_draft_not_found", "Draft not found in this session")
    run = db.get(AnalysisRun, draft.analysis_run_id)
    source = db.scalar(select(GmailImport).where(GmailImport.session_hash == session_hash(request),
                                                GmailImport.latest_analysis_run_id == run.id,
                                                GmailImport.chat_id == run.chat_id))
    if source is None or source.source_metadata["gmail_message_id"] != payload.original_message_id or source.source_metadata["gmail_thread_id"] != payload.thread_id:
        raise gmail_error(403, "gmail_draft_forbidden", "Draft source does not belong to this session")
    require_chat(db, payload.project_id, run.chat_id)
    original = await get_message(request, db, settings, payload.original_message_id)
    _validate_reply_target(payload, original)
    data = await api_request(request, db, settings, "PUT", "/drafts/" + draft_id,
                             json={"message": {"threadId": payload.thread_id, "raw": _mime_reply(payload, original)}})
    if data.get("id") != draft_id:
        raise gmail_error(502, "gmail_api_error", "Gmail returned an unexpected draft identifier")
    return DraftResponse(draft_id=draft_id, created=False)
