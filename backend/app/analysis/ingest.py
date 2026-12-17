"""Multi-modal ingest for analysis input.

Produces a plain-text `ClientInput.text` from an upload. Text and markdown are
read as-is; .docx is parsed with the standard-library zipfile + XML parser so
no extra dependency is required. PDFs and audio are listed as the next
integrations to add (pdfminer / Whisper), but intentionally left as a clear
error today so the frontend can route them to the right UX.
"""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree as ET


_DOCX_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


class UnsupportedUpload(ValueError):
    """Signals a format we have not wired up yet. Pair with HTTP 415."""


def extract_text(filename: str, payload: bytes) -> str:
    """Return a best-effort plain-text transcript of an uploaded file."""
    lower = filename.lower()
    if lower.endswith((".txt", ".md", ".markdown")):
        return payload.decode("utf-8", errors="replace").strip()
    if lower.endswith(".docx"):
        return _extract_docx(payload)
    if lower.endswith(".pdf"):
        raise UnsupportedUpload("PDF ingest requires pdfminer; not yet wired up")
    if lower.endswith((".mp3", ".wav", ".m4a", ".ogg")):
        raise UnsupportedUpload("Audio ingest requires a transcription backend; not yet wired up")
    raise UnsupportedUpload(f"Unsupported upload format: {filename}")


def _extract_docx(payload: bytes) -> str:
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile as exc:
        raise UnsupportedUpload("Not a valid .docx file") from exc
    try:
        document_xml = archive.read("word/document.xml")
    except KeyError as exc:
        raise UnsupportedUpload("Missing word/document.xml in .docx") from exc
    root = ET.fromstring(document_xml)
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{{{_DOCX_NS['w']}}}p"):
        pieces = [node.text or "" for node in paragraph.iter(f"{{{_DOCX_NS['w']}}}t")]
        text = "".join(pieces).strip()
        if text:
            paragraphs.append(text)
    return re.sub(r"\n{3,}", "\n\n", "\n\n".join(paragraphs)).strip()
