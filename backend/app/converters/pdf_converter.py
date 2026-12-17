"""Structured, deterministic PDF-to-Markdown conversion using PyMuPDF."""

from __future__ import annotations

from io import BytesIO
from time import perf_counter
from typing import Any

from app.config import Settings, get_settings
from app.converters.base import BaseConverter
from app.converters.contracts import ConversionResult, ConversionWarning, SourceSegment, SourceType, ValidatedInput
from app.converters.errors import EmptyInputError, InvalidFileError, MissingDependencyError


def _load_pymupdf() -> Any:
    try:
        import pymupdf  # type: ignore
    except ImportError as exc:
        raise MissingDependencyError("PDF conversion requires the optional 'pymupdf' package") from exc
    return pymupdf


def _clean(text: str) -> str:
    return " ".join(text.replace("\u00a0", " ").split()).strip()


def _markdown_table(table: Any) -> str | None:
    rows = table.extract() or []
    rows = [[_clean(str(cell or "")) for cell in row] for row in rows]
    rows = [row for row in rows if any(row)]
    if not rows:
        return None
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    escape = lambda value: value.replace("|", "\\|").replace("\n", "<br>")
    head = "| " + " | ".join(escape(v) for v in rows[0]) + " |"
    rule = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = ["| " + " | ".join(escape(v) for v in row) + " |" for row in rows[1:]]
    return "\n".join([head, rule, *body])


def _is_inside(bbox: tuple[float, float, float, float], tables: list[tuple[float, float, float, float]]) -> bool:
    x0, y0, x1, y1 = bbox
    area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return bool(area) and any(
        max(0.0, min(x1, tx1) - max(x0, tx0)) * max(0.0, min(y1, ty1) - max(y0, ty0)) >= area * 0.5
        for tx0, ty0, tx1, ty1 in tables
    )


def _block_markdown(block: dict[str, Any]) -> str:
    lines: list[str] = []
    spans = [span for line in block.get("lines", []) for span in line.get("spans", [])]
    for line in block.get("lines", []):
        value = _clean("".join(str(span.get("text", "")) for span in line.get("spans", [])))
        if value:
            lines.append(value)
    text = "\n".join(lines).strip()
    if not text:
        return ""
    if spans:
        sizes = [float(span.get("size", 0)) for span in spans if span.get("text", "").strip()]
        avg_size = sum(sizes) / len(sizes) if sizes else 0
        bold = any(int(span.get("flags", 0)) & 16 for span in spans)
        if (avg_size >= 16 or (bold and avg_size >= 12)) and len(text) <= 180 and "\n" not in text:
            return f"## {text}"
    list_markers = ("• ", "▪ ", "‣ ", "- ", "* ", "� ")
    if text.startswith(list_markers):
        return "\n".join(f"- {line[2:].strip()}" if line.startswith(list_markers) else line for line in text.splitlines())
    return text


def _ordered_blocks(blocks: list[dict[str, Any]], page_width: float) -> tuple[list[dict[str, Any]], bool]:
    usable = [block for block in blocks if block.get("type") == 0 and _block_markdown(block)]
    if len(usable) < 3:
        return sorted(usable, key=lambda b: (b["bbox"][1], b["bbox"][0])), False
    xs = sorted(float(block["bbox"][0]) for block in usable)
    gap_at = max(range(len(xs) - 1), key=lambda i: xs[i + 1] - xs[i])
    if xs[gap_at + 1] - xs[gap_at] > page_width * 0.18:
        left = [b for b in usable if b["bbox"][0] <= xs[gap_at]]
        right = [b for b in usable if b["bbox"][0] > xs[gap_at]]
        return sorted(left, key=lambda b: (b["bbox"][1], b["bbox"][0])) + sorted(right, key=lambda b: (b["bbox"][1], b["bbox"][0])), False
    return sorted(usable, key=lambda b: (b["bbox"][1], b["bbox"][0])), xs[gap_at + 1] - xs[gap_at] > page_width * 0.1


class PdfConverter(BaseConverter):
    name = "pdf"
    supported_source_types = (SourceType.DOCUMENT,)
    supported_extensions = (".pdf",)
    supported_mime_types = ("application/pdf",)

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        pymupdf = _load_pymupdf()
        cfg = self.settings or get_settings()
        if not validated_input.content[:1024].lstrip().startswith(b"%PDF-"):
            raise InvalidFileError("File does not have a valid PDF signature")
        started = perf_counter()
        warnings: list[ConversionWarning] = []
        chunks: list[tuple[int, float, str, str]] = []
        try:
            document = pymupdf.open(stream=validated_input.content, filetype="pdf")
        except Exception as exc:
            raise InvalidFileError("PDF is corrupt or cannot be opened") from exc
        try:
            if document.needs_pass:
                raise InvalidFileError("PDF is password-protected and no password was provided", details={"encrypted": True})
            page_count = len(document)
            if page_count == 0:
                raise EmptyInputError("PDF contains no pages")
            if page_count > cfg.conversion_pdf_max_pages:
                raise InvalidFileError(f"PDF page count ({page_count}) exceeds maximum ({cfg.conversion_pdf_max_pages})")
            for page_index in range(page_count):
                page = document[page_index]
                page_no = page_index + 1
                raw = page.get_text("dict", sort=False)
                table_boxes: list[tuple[float, float, float, float]] = []
                try:
                    finder = page.find_tables()
                    for table in finder.tables:
                        md = _markdown_table(table)
                        if md:
                            bbox = tuple(float(v) for v in table.bbox)
                            table_boxes.append(bbox)
                            chunks.append((page_no, bbox[1], md, "table"))
                except (AttributeError, TypeError, RuntimeError):
                    pass
                page_chunks_before = len(chunks)
                ordered, ambiguous = _ordered_blocks(
                    [b for b in raw.get("blocks", []) if b.get("type") == 0 and not _is_inside(tuple(b.get("bbox", (0, 0, 0, 0))), table_boxes)],
                    float(page.rect.width),
                )
                if ambiguous:
                    warnings.append(ConversionWarning(code="ambiguous_reading_order", message="Page layout has an uncertain reading order", location=f"page {page_no}"))
                for block in ordered:
                    text = _block_markdown(block)
                    if text:
                        chunks.append((page_no, float(block["bbox"][1]), text, "paragraph"))
                meaningful = len(chunks) > page_chunks_before
                if not meaningful:
                    if cfg.conversion_pdf_ocr_enabled:
                        try:
                            import pytesseract  # type: ignore
                            from PIL import Image  # type: ignore
                            scale = cfg.conversion_pdf_ocr_dpi / 72.0
                            width = max(1, int(page.rect.width * scale))
                            height = max(1, int(page.rect.height * scale))
                            if width * height > cfg.conversion_pdf_ocr_max_pixels:
                                warnings.append(ConversionWarning(code="ocr_render_limit", message="OCR skipped because the rendered page exceeds the configured pixel limit", location=f"page {page_no}"))
                                continue
                            pixmap = page.get_pixmap(dpi=cfg.conversion_pdf_ocr_dpi, alpha=False)
                            text = _clean(pytesseract.image_to_string(Image.open(BytesIO(pixmap.tobytes("png"))), lang=cfg.conversion_pdf_ocr_language, timeout=cfg.conversion_pdf_ocr_timeout_seconds))
                            if text:
                                chunks.append((page_no, 0.0, text, "ocr"))
                            else:
                                warnings.append(ConversionWarning(code="ocr_no_text", message="OCR found no meaningful text", location=f"page {page_no}"))
                        except ImportError:
                            warnings.append(ConversionWarning(code="ocr_dependency_missing", message="OCR dependencies are not installed", location=f"page {page_no}"))
                        except FileNotFoundError:
                            warnings.append(ConversionWarning(code="ocr_dependency_missing", message="The OCR executable is unavailable", location=f"page {page_no}"))
                        except Exception as exc:
                            if type(exc).__name__ == "TesseractError" and "timeout" in str(exc).lower():
                                warnings.append(ConversionWarning(code="ocr_timeout", message="OCR timed out for this page", location=f"page {page_no}"))
                            else:
                                warnings.append(ConversionWarning(code="ocr_failed", message="OCR failed for this page", location=f"page {page_no}"))
                    else:
                        warnings.append(ConversionWarning(code="image_only_page", message="Page has no meaningful embedded text; OCR is disabled", location=f"page {page_no}"))
        finally:
            document.close()
        if not chunks:
            raise EmptyInputError("PDF contains no meaningful embedded text and OCR is unavailable or disabled", details={"warnings": [w.model_dump() for w in warnings]})
        chunks.sort(key=lambda item: (item[0], item[1]))
        parts: list[str] = []
        segments: list[SourceSegment] = []
        for index, (page_no, _y, text, _kind) in enumerate(chunks):
            if parts:
                parts.append("\n\n")
            start = sum(len(part) for part in parts)
            parts.append(text)
            end = start + len(text)
            segments.append(SourceSegment(text=text, start_offset=start, end_offset=end, page_number=page_no, paragraph_index=index))
        markdown = "".join(parts)
        return ConversionResult(markdown=markdown, original_filename=validated_input.filename, detected_mime_type="application/pdf", source_type=SourceType.DOCUMENT, converter_name=self.name, character_count=len(markdown), conversion_duration_seconds=perf_counter() - started, page_count=page_count, warnings=warnings, segments=segments)
