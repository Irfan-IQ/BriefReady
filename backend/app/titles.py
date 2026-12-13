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


def refine_title_from_response(response_json: dict | None, raw_input: str | None) -> str | None:
    """Pick a cleaner title from a finished analysis response.

    Preference order:
      1. The first level-1 heading of ``brief_markdown`` (``# Heading``).
      2. The first confirmed requirement statement.
    Returns ``None`` when nothing better than the pasted-text derivation is
    available, so the caller can leave the current title alone.
    """

    if not response_json:
        return None

    brief = response_json.get("brief_markdown") or ""
    for line in str(brief).splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            candidate = derive_title(stripped[2:], fallback="")
            if candidate:
                return candidate

    for req in response_json.get("requirements") or []:
        if isinstance(req, dict) and req.get("status") == "confirmed":
            candidate = derive_title(req.get("statement"), fallback="")
            if candidate:
                return candidate

    # Fallback to the pasted text (same rule the initial derivation used);
    # the caller already applied this, so returning None avoids a no-op write.
    _ = raw_input
    return None
