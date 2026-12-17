"""Immutable, offset-preserving evidence segments."""

import re
from pydantic import BaseModel, ConfigDict, Field

from app.schemas import SourceEvidence


class SourceSegment(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    id: str
    text: str
    normalized_text: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    order: int
    origin: dict[str, str] = Field(default_factory=dict)


def segment_source(text: str, source_id: str, origin: dict[str, str] | None = None) -> list[SourceSegment]:
    """Split on sentence endings and line boundaries, retaining exact source spans.

    Clauses remain together so conjunctions and negation keep their context.
    """
    spans: list[tuple[int, int]] = []
    for line in re.finditer(r"[^\r\n]+", text):
        raw = line.group()
        cursor = 0
        for boundary in re.finditer(r"(?<=[.!?])\s+(?=(?:[\"'([])?[A-Z0-9])", raw):
            preceding_word = re.search(r"([A-Za-z]+)\.$", raw[:boundary.start()])
            if preceding_word and preceding_word.group(1).casefold() in {"mr", "mrs", "ms", "dr", "prof", "etc", "vs", "e", "g"}:
                continue
            spans.append((line.start() + cursor, line.start() + boundary.start()))
            cursor = boundary.end()
        spans.append((line.start() + cursor, line.end()))
    result = []
    for start, end in spans:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start == end:
            continue
        original = text[start:end]
        result.append(SourceSegment(source_id=source_id, id=f"S{len(result)+1:03d}", text=original,
                                    normalized_text=" ".join(original.split()), start=start, end=end,
                                    order=len(result), origin=origin or {}))
    return result


def resolve_evidence(ids: list[str], segments: list[SourceSegment]) -> list[SourceEvidence]:
    lookup = {f"{segment.source_id}:{segment.id}": segment for segment in segments}
    counts: dict[str, int] = {}
    for segment in segments:
        counts[segment.id] = counts.get(segment.id, 0) + 1
    lookup.update({segment.id: segment for segment in segments if counts[segment.id] == 1})
    if any(item not in lookup for item in ids):
        raise ValueError("Unknown evidence segment ID")
    return [SourceEvidence(source_id=lookup[item].source_id, quote=lookup[item].text,
                           start=lookup[item].start, end=lookup[item].end) for item in ids]


def segment_sources(sources: list[tuple[str, str, dict[str, str] | None]]) -> list[SourceSegment]:
    """Segment several documents; references use source_id:S001 when IDs repeat."""
    source_ids = [source_id for source_id, _, _ in sources]
    if len(set(source_ids)) != len(source_ids):
        raise ValueError("Duplicate source document ID")
    return [segment for source_id, text, origin in sources
            for segment in segment_source(text, source_id, origin)]
