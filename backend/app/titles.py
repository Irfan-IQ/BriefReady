"""Derive project / chat titles from the first lines of a pasted message.

The frontend guest store mirrors this rule in TypeScript; keep the two
implementations aligned (see docs/COMPOSER_FLOW.md).
"""

from __future__ import annotations

import re

_MAX_LEN = 60
_TRAILING_PUNCT = ".,:;!?-—"  # last char is em dash


def _collapse_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _trim_to_word_boundary(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    cut = value.rfind(" ", 0, limit + 1)
    if cut <= 0:
        return value[:limit].rstrip()
    return value[:cut].rstrip()


def derive_title(raw: str | None, *, fallback: str) -> str:
    """Produce a short, human-readable title from a pasted message.

    1. Trim + collapse whitespace.
    2. Keep up to the first ``_MAX_LEN`` characters.
    3. Cut at the last word boundary within that window.
    4. Strip trailing punctuation.
    5. Fall back to ``fallback`` if the result is empty.
    """

    if not raw:
        return fallback
    collapsed = _collapse_whitespace(raw)
    if not collapsed:
        return fallback
    trimmed = _trim_to_word_boundary(collapsed, _MAX_LEN).rstrip(_TRAILING_PUNCT).strip()
    return trimmed or fallback


def derive_project_title(raw: str | None) -> str:
    return derive_title(raw, fallback="Untitled project")


def derive_chat_title(raw: str | None) -> str:
    return derive_title(raw, fallback="New chat")


def normalize_generated_title(raw: str | None) -> str | None:
    """Keep an LLM title short and usable, or let the caller use its fallback."""
    candidate = derive_title(raw, fallback="").strip("\"'`# ")
    if candidate.casefold() in {"draft brief", "new chat", "untitled project"}:
        return None
    return candidate or None


def refine_title_from_response(response_json: dict | None) -> str | None:
    """Read the explicit title from an analysis response, if one exists."""

    if not response_json:
        return None

    return normalize_generated_title(response_json.get("chat_title"))
