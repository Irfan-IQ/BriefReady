"""Regenerate offline frontend handover examples without Google credentials."""

import asyncio
import base64
import json
from pathlib import Path

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.pipeline import analyze
from app.integrations.gmail.normalizer import analysis_text, normalize_message
from app.schemas import ClientInput

ROOT = Path(__file__).resolve().parents[2] / "shared" / "fixtures" / "gmail"
ROOT.mkdir(parents=True, exist_ok=True)


def write(name: str, data: dict) -> None:
    (ROOT / f"{name}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


body = "Please build a four-page bakery website with online ordering. Our budget is $2,000. Could we launch by 15 March 2027?"
raw = {"id": "18c9a4f2b103", "threadId": "18c9a4f2b100", "internalDate": "1794333600000",
       "snippet": "Please build a four-page bakery website", "labelIds": ["INBOX", "UNREAD"],
       "payload": {"mimeType": "text/plain", "headers": [
           {"name": "From", "value": "Amira Patel <amira@willowbakery.example>"},
           {"name": "To", "value": "studio@example.com"},
           {"name": "Subject", "value": "Bakery website request"},
           {"name": "Message-ID", "value": "<bakery-brief-1@willowbakery.example>"},
           {"name": "Reply-To", "value": "amira@willowbakery.example"}],
           "body": {"data": base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")}}}
detail = normalize_message(raw, include_body=True)
summary = normalize_message(raw).model_dump(mode="json")
detail_json = detail.model_dump(mode="json")
text, spans = analysis_text([detail])
client_input = ClientInput(text=text, source_id="message:18c9a4f2b103", project_type="software")
analysis = asyncio.run(analyze(client_input, MockGeminiProvider())).model_dump(mode="json")
project_id = "11111111-1111-4111-8111-111111111111"
chat_id = "22222222-2222-4222-8222-222222222222"
run = {"id": analysis["analysis_id"], "chat_id": chat_id,
       "source_message_id": "33333333-3333-4333-8333-333333333333",
       "created_at": "2026-12-11T10:00:00Z", "response": analysis}
source_metadata = {"source_type": "gmail", "selection": "message",
                   "gmail_message_id": detail.id, "gmail_thread_id": detail.thread_id, "messages": spans}
unresolved_ids = {r["id"] for r in analysis["requirements"] if r["status"] in {"unclear", "missing"}}
questions = [q for q in analysis["questions"] if any(i in unresolved_ids for i in q["requirement_ids"])]
questions.sort(key=lambda q: (q["priority"], not q["blocking"], q["id"]))
question_ids = [q["id"] for q in questions]
reply = {"recipient": detail.reply_to, "subject": "Re: " + detail.subject,
         "body": "Thanks for sharing your request. To prepare an accurate project brief, could you clarify:\n\n" +
                 ("\n".join(f"{n}. {q['question']}" for n, q in enumerate(questions, 1)) if questions else "I have the details needed for the current brief.") +
                 "\n\nThanks,\nBriefReady",
         "original_message_id": detail.id, "thread_id": detail.thread_id,
         "project_id": project_id, "analysis_id": analysis["analysis_id"], "question_ids": question_ids}

write("disconnected-account", {"connected": False, "email": None, "scopes": []})
write("connected-account", {"connected": True, "email": "studio@example.com", "scopes": [
    "https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.compose"]})
write("inbox-listing", {"messages": [summary], "next_page_token": "page_2_token", "result_size_estimate": 12})
write("search-results", {"messages": [summary], "next_page_token": None, "result_size_estimate": 1})
write("email-detail", detail_json)
write("thread-detail", {"id": detail.thread_id, "messages": [detail_json]})
write("analysis-response", analysis)
write("email-import-success", {"imported": True, "source_key": client_input.source_id,
                               "source_metadata": source_metadata, "analysis": run})
write("clarification-reply", reply)
write("draft-creation", {"draft_id": "r847230199381", "created": True})
write("oauth-error", {"error": {"code": "gmail_invalid_state", "message": "Invalid or expired OAuth state"}})
write("expired-authorization", {"error": {"code": "gmail_auth_expired", "message": "Reconnect Gmail to continue"}})
write("revoked-authorization", {"error": {"code": "gmail_auth_expired", "message": "Google authorization failed"}})
print(f"Wrote {len(list(ROOT.glob('*.json')))} Gmail fixtures to {ROOT}")
