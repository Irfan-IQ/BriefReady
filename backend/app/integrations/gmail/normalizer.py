"""Turn Gmail payloads into inert, readable text; never render remote HTML."""

import base64
import binascii
import re
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses, parseaddr
from html.parser import HTMLParser

from app.integrations.gmail.schemas import EmailDetail, EmailSummary, ThreadDetail


class _TextHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.suppress = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "svg", "iframe", "head"}:
            self.suppress += 1
        elif tag in {"p", "br", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "svg", "iframe", "head"} and self.suppress:
            self.suppress -= 1
        elif tag in {"p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.suppress:
            self.parts.append(data)


def html_to_text(value: str) -> str:
    parser = _TextHTML()
    parser.feed(value)
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()


def _decode_data(data: str, charset: str | None) -> str:
    try:
        raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except (binascii.Error, ValueError):
        return ""
    try:
        return raw.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _body_candidates(part: dict) -> tuple[list[str], list[str], bool]:
    plain: list[str] = []
    html: list[str] = []
    attachment = bool(part.get("filename"))
    if attachment:
        return plain, html, True
    data = part.get("body", {}).get("data")
    if data:
        mime = part.get("mimeType", "").lower()
        content_type = next((h.get("value", "") for h in part.get("headers", []) if h.get("name", "").lower() == "content-type"), "")
        match = re.search(r"charset=[\"']?([^\s;\"']+)", content_type, re.I)
        decoded = _decode_data(data, match.group(1) if match else None)
        if mime == "text/plain":
            plain.append(decoded)
        elif mime == "text/html":
            html.append(html_to_text(decoded))
    for child in part.get("parts", []):
        p, h, a = _body_candidates(child)
        plain.extend(p)
        html.extend(h)
        attachment = attachment or a
    return plain, html, attachment


def _headers(payload: dict) -> dict[str, str]:
    return {h.get("name", "").lower(): h.get("value", "") for h in payload.get("headers", [])}


def _subject(value: str) -> str:
    try:
        return str(make_header(decode_header(value)))
    except (ValueError, UnicodeError):
        return value


def normalize_message(data: dict, *, include_body: bool = False) -> EmailSummary | EmailDetail:
    payload = data.get("payload") or {}
    headers = _headers(payload)
    sender_name, sender_email = parseaddr(headers.get("from", ""))
    timestamp = None
    if data.get("internalDate"):
        try:
            timestamp = datetime.fromtimestamp(int(data["internalDate"]) / 1000, timezone.utc)
        except (ValueError, OverflowError):
            pass
    plain, html, attachment = _body_candidates(payload) if include_body else ([], [], _has_attachment(payload))
    common = dict(
        id=data.get("id", ""), thread_id=data.get("threadId", ""), sender_name=_subject(sender_name),
        sender_email=sender_email, recipients=[email for _, email in getaddresses([headers.get("to", "")])],
        subject=_subject(headers.get("subject", "")), timestamp=timestamp,
        snippet=data.get("snippet", ""), unread="UNREAD" in data.get("labelIds", []), has_attachments=attachment,
    )
    if not include_body:
        return EmailSummary(**common)
    return EmailDetail(**common, body_text="\n".join(plain).strip() or "\n".join(html).strip(),
                       message_id_header=headers.get("message-id"), references_header=headers.get("references"),
                       reply_to=headers.get("reply-to"))


def _has_attachment(part: dict) -> bool:
    return bool(part.get("filename")) or any(_has_attachment(p) for p in part.get("parts", []))


def normalize_thread(data: dict) -> ThreadDetail:
    messages = [normalize_message(m, include_body=True) for m in data.get("messages", [])]
    messages.sort(key=lambda m: m.timestamp or datetime.min.replace(tzinfo=timezone.utc))
    return ThreadDetail(id=data.get("id", ""), messages=messages)


def analysis_text(messages: list[EmailDetail]) -> tuple[str, list[dict]]:
    """Return exact analysis text and offsets to each email's original body."""
    chunks: list[str] = []
    metadata: list[dict] = []
    position = 0
    for message in messages:
        # Strip common quoted-history blocks while retaining each email's own content.
        body = re.split(r"(?m)^On .+ wrote:\s*$|^> .*$|^-----Original Message-----", message.body_text, maxsplit=1)[0].rstrip()
        header = f"From: {message.sender_name} <{message.sender_email}>\nSubject: {message.subject}\nDate: {message.timestamp.isoformat() if message.timestamp else 'unknown'}\n\n"
        chunk = header + body
        if chunks:
            chunks.append("\n\n---\n\n")
            position += 7
        body_start = position + len(header)
        chunks.append(chunk)
        metadata.append({"gmail_message_id": message.id, "gmail_thread_id": message.thread_id,
                         "sender": message.sender_email, "subject": message.subject,
                         "timestamp": message.timestamp.isoformat() if message.timestamp else None,
                         "original_content": message.body_text, "start": position, "end": position + len(chunk),
                         "body_start": body_start, "body_end": body_start + len(body)})
        position += len(chunk)
    return "".join(chunks), metadata
