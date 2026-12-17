"""Structured DOCX conversion and optional legacy .doc LibreOffice bridge."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from time import perf_counter
from typing import Any, Iterable
from urllib.parse import quote

from app.config import Settings, get_settings
from app.converters.base import BaseConverter
from app.converters.contracts import ConversionResult, ConversionWarning, SourceSegment, SourceType, ValidatedInput
from app.converters.errors import EmptyInputError, InvalidFileError, MissingDependencyError, ConversionTimeoutError

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"w": W_NS, "r": R_NS}


def _clean(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split()).strip()


def _validate_container(content: bytes, settings: Settings) -> None:
    if not content.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        raise InvalidFileError("File does not have a valid DOCX ZIP container signature")
    try:
        with zipfile.ZipFile(__import__("io").BytesIO(content)) as archive:
            infos = archive.infolist()
            if len(infos) > settings.conversion_docx_max_members:
                raise InvalidFileError("DOCX contains too many ZIP members")
            total = 0
            for info in infos:
                name = info.filename.replace("\\", "/")
                if name.startswith("/") or any(part == ".." for part in name.split("/")):
                    raise InvalidFileError("DOCX contains an unsafe ZIP member path")
                total += info.file_size
                if total > settings.conversion_docx_max_uncompressed_bytes:
                    raise InvalidFileError("DOCX decompressed size exceeds configured limit")
                if info.compress_size and info.file_size / info.compress_size > settings.conversion_docx_max_compression_ratio:
                    raise InvalidFileError("DOCX contains a suspiciously compressed ZIP member")
            required = {"[Content_Types].xml", "word/document.xml"}
            if not required.issubset(archive.namelist()):
                raise InvalidFileError("DOCX is missing required package parts")
            try:
                archive.testzip()
            except (RuntimeError, zipfile.BadZipFile) as exc:
                raise InvalidFileError("DOCX ZIP integrity check failed") from exc
    except zipfile.BadZipFile as exc:
        raise InvalidFileError("DOCX is not a valid ZIP archive") from exc


def _load_docx():
    try:
        from docx import Document
        from docx.document import Document as DocumentType
        from docx.table import Table, _Cell
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise MissingDependencyError("DOCX conversion requires the 'python-docx' package") from exc
    return Document, DocumentType, Table, _Cell, Paragraph


def _iter_body(document: Any, Table: Any, Paragraph: Any) -> Iterable[Any]:
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == f"{{{W_NS}}}p":
            yield Paragraph(child, document)
        elif child.tag == f"{{{W_NS}}}tbl":
            yield Table(child, document)


def _run_text(run_element: Any, *, bold: bool = False, italic: bool = False) -> str:
    props = run_element.find("w:rPr", NS)
    is_bold = bold or (props is not None and props.find("w:b", NS) is not None)
    is_italic = italic or (props is not None and props.find("w:i", NS) is not None)
    value = "".join(node.text or "" for node in run_element.findall("w:t", NS))
    value += "\t" * len(run_element.findall("w:tab", NS))
    if not value:
        return value
    leading = value[: len(value) - len(value.lstrip())]
    trailing = value[len(value.rstrip()) :]
    core = value.strip()
    if is_bold and core:
        core = f"**{core}**"
    if is_italic and core:
        core = f"*{core}*"
    return leading + core + trailing


def _paragraph_text(paragraph: Any, document: Any) -> str:
    pieces: list[str] = []
    for child in paragraph._p.iterchildren():
        if child.tag == f"{{{W_NS}}}r":
            pieces.append(_run_text(child))
        elif child.tag == f"{{{W_NS}}}hyperlink":
            text = "".join(_run_text(run) for run in child.findall("w:r", NS))
            rel_id = child.get(f"{{{R_NS}}}id")
            target = None
            if rel_id and rel_id in document.part.rels:
                target = document.part.rels[rel_id].target_ref
            pieces.append(f"[{text}]({target})" if target else text)
    return "".join(pieces).strip()


def _list_info(paragraph: Any) -> tuple[int, str] | None:
    ppr = paragraph._p.find("w:pPr", NS)
    num_pr = ppr.find("w:numPr", NS) if ppr is not None else None
    style = (paragraph.style.name or "").lower() if paragraph.style else ""
    level = int(num_pr.find("w:ilvl", NS).get(f"{{{W_NS}}}val", "0")) if num_pr is not None and num_pr.find("w:ilvl", NS) is not None else 0
    if num_pr is not None and num_pr.find("w:numId", NS) is not None:
        num_id = num_pr.find("w:numId", NS).get(f"{{{W_NS}}}val")
        numbering = paragraph.part.numbering_part.element
        num = numbering.find(f"w:num[@w:numId='{num_id}']", NS)
        abstract_id = num.find("w:abstractNumId", NS).get(f"{{{W_NS}}}val") if num is not None else None
        abstract = numbering.find(f"w:abstractNum[@w:abstractNumId='{abstract_id}']", NS) if abstract_id else None
        level_node = abstract.find(f"w:lvl[@w:ilvl='{level}']", NS) if abstract is not None else None
        fmt = level_node.find("w:numFmt", NS).get(f"{{{W_NS}}}val") if level_node is not None and level_node.find("w:numFmt", NS) is not None else "bullet"
        return level, "bullet" if fmt in {"bullet", "none"} else "number"
    style_match = re.search(r"\b(list\s+)?(bullet|number)(?:\s+(\d+))?\b", style)
    if style_match:
        if style_match.group(3):
            level = max(level, int(style_match.group(3)) - 1)
        return level, "bullet" if style_match.group(2) == "bullet" else "number"
    return None


def _heading_level(paragraph: Any) -> int | None:
    name = paragraph.style.name if paragraph.style else ""
    match = re.match(r"Heading\s+(\d+)$", name or "", re.I)
    return int(match.group(1)) if match else None


def _table_markdown(table: Any) -> tuple[str, bool]:
    rows: list[list[str]] = []
    merged = False
    for row in table.rows:
        values: list[str] = []
        seen: set[int] = set()
        for cell in row.cells:
            identity = id(cell._tc)
            if identity in seen:
                merged = True
            seen.add(identity)
            values.append(_clean(" ".join(_paragraph_text(p, cell) for p in cell.paragraphs)))
        rows.append(values)
    if not rows:
        return "", merged
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    esc = lambda value: value.replace("|", "\\|")
    return "\n".join(
        ["| " + " | ".join(esc(v) for v in rows[0]) + " |", "| " + " | ".join("---" for _ in range(width)) + " |"]
        + ["| " + " | ".join(esc(v) for v in row) + " |" for row in rows[1:]]
    ), merged


class DocxConverter(BaseConverter):
    name = "docx"
    supported_source_types = (SourceType.DOCUMENT,)
    supported_extensions = (".docx",)
    supported_mime_types = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",)

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        Document, _DocumentType, Table, _Cell, Paragraph = _load_docx()
        cfg = self.settings or get_settings()
        _validate_container(validated_input.content, cfg)
        started = perf_counter()
        warnings: list[ConversionWarning] = []
        with zipfile.ZipFile(__import__("io").BytesIO(validated_input.content)) as archive:
            if "word/vbaProject.bin" in archive.namelist():
                warnings.append(ConversionWarning(code="macros_not_executed", message="VBA macros were not executed or converted"))
        try:
            document = Document(__import__("io").BytesIO(validated_input.content))
        except Exception as exc:
            raise InvalidFileError("DOCX cannot be parsed") from exc
        if document.inline_shapes:
            warnings.append(ConversionWarning(code="embedded_images", message="Embedded images were not converted"))
        if document.element.body.xpath(".//w:txbxContent"):
            warnings.append(ConversionWarning(code="floating_text_box", message="Floating text box content may not be in document body order"))
        if document.element.body.xpath(".//w:object"):
            warnings.append(ConversionWarning(code="embedded_object", message="Embedded objects were not executed or converted"))
        parts: list[str] = []
        segments: list[SourceSegment] = []
        section_heading: str | None = None
        paragraph_index = 0

        def add(text: str, page: int | None = None) -> None:
            nonlocal paragraph_index
            text = text.rstrip()
            if not text.strip():
                return
            if parts:
                parts.append("\n\n")
            start = sum(len(part) for part in parts)
            parts.append(text)
            end = start + len(text)
            segments.append(SourceSegment(text=text, start_offset=start, end_offset=end, paragraph_index=paragraph_index, section_heading=section_heading))
            paragraph_index += 1

        headers: set[str] = set()
        footers: set[str] = set()
        for section in document.sections:
            header = _clean("\n".join(_paragraph_text(p, document) for p in section.header.paragraphs))
            footer = _clean("\n".join(_paragraph_text(p, document) for p in section.footer.paragraphs))
            if header and header not in headers:
                headers.add(header)
                add(f"> Header: {header}")
            if footer and footer not in footers:
                footers.add(footer)
        for item in _iter_body(document, Table, Paragraph):
            if isinstance(item, Paragraph):
                text = _paragraph_text(item, document)
                if not text:
                    continue
                level = _heading_level(item)
                if level:
                    heading = f"{'#' * min(level, 6)} {text}"
                    section_heading = text
                    add(heading)
                    continue
                list_info = _list_info(item)
                if list_info:
                    nesting, kind = list_info
                    marker = "-" if kind == "bullet" else "1."
                    text = f"{'  ' * nesting}{marker} {text}"
                add(text)
            elif isinstance(item, Table):
                markdown, merged = _table_markdown(item)
                if markdown:
                    if merged:
                        warnings.append(ConversionWarning(code="ambiguous_merged_table", message="Merged table cells were flattened approximately"))
                    add(markdown)
        for footer in sorted(footers):
            add(f"> Footer: {footer}")
        if not parts:
            raise EmptyInputError("DOCX contains no meaningful body content")
        markdown = "".join(parts)
        return ConversionResult(markdown=markdown, original_filename=validated_input.filename, detected_mime_type=validated_input.mime_type, source_type=SourceType.DOCUMENT, converter_name=self.name, character_count=len(markdown), conversion_duration_seconds=perf_counter() - started, warnings=warnings, segments=segments)


class LegacyDocConverter(BaseConverter):
    name = "doc"
    supported_source_types = (SourceType.DOCUMENT,)
    supported_extensions = (".doc",)
    supported_mime_types = ("application/msword",)

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        cfg = self.settings or get_settings()
        if not cfg.conversion_legacy_doc_enabled:
            raise MissingDependencyError("Legacy DOC conversion is disabled by configuration")
        binary = shutil.which(cfg.conversion_libreoffice_binary)
        if not binary:
            raise MissingDependencyError("Legacy .doc conversion requires LibreOffice (soffice) on PATH")
        with tempfile.TemporaryDirectory(prefix="briefready-doc-") as directory:
            root = Path(directory)
            source = root / "source.doc"
            output = root / "source.docx"
            profile = root / "profile"
            source.write_bytes(validated_input.content)
            command = [binary, "--headless", "--nologo", "--nodefault", "--nofirststartwizard", "--safe-mode", f"-env:UserInstallation={profile.as_uri()}", "--convert-to", "docx:Office Open XML Text", "--outdir", str(root), str(source)]
            try:
                completed = subprocess.run(command, cwd=str(root), shell=False, check=False, capture_output=True, timeout=cfg.conversion_legacy_doc_timeout_seconds)
            except subprocess.TimeoutExpired as exc:
                raise ConversionTimeoutError("LibreOffice legacy DOC conversion timed out") from exc
            if completed.returncode != 0 or not output.exists():
                raise InvalidFileError("LibreOffice could not convert the legacy DOC file")
            if output.stat().st_size > cfg.conversion_max_file_bytes:
                raise InvalidFileError("LibreOffice output exceeds configured file size limit")
            result = DocxConverter(cfg).convert(validated_input.model_copy(update={"content": output.read_bytes(), "filename": (validated_input.safe_filename or "source.docx").rsplit(".", 1)[0] + ".docx", "extension": ".docx", "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}))
            return result.model_copy(update={"converter_name": self.name, "detected_mime_type": "application/msword"})
