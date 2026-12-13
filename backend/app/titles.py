"""Derive project titles and short offline chat titles from client messages.

The frontend guest store mirrors this rule in TypeScript; keep the two
implementations aligned (see docs/COMPOSER_FLOW.md).
"""

from __future__ import annotations

import re

_MAX_LEN = 60
_TRAILING_PUNCT = ".,:;!?-—"  # last char is em dash
_WORDS = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")
_HEADER = re.compile(r"^(?:from|to|date|subject|cc|bcc):", re.IGNORECASE)
_CHAT_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "build", "by", "can", "could", "create",
    "do", "for", "from", "have", "i", "in", "is", "it", "make", "me", "my", "need",
    "of", "on", "our", "please", "should", "some", "that", "the", "their", "this",
    "to", "us", "want", "we", "with", "would", "you", "your",
}
_CHAT_TOPICS = (
    ("landing", "page"), ("web", "app"), ("mobile", "app"), ("booking", "system"),
    ("online", "store"), ("website",), ("dashboard",), ("app",), ("logo",),
    ("report",), ("presentation",), ("portal",), ("store",), ("api",),
    ("automation",), ("integration",), ("chatbot",), ("campaign",),
)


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
    """Pick a short subject phrase without needing Gemini or an NLP download."""
    if not raw or not raw.strip():
        return "New chat"
    lines = [line.strip() for line in raw.splitlines() if line.strip() and not _HEADER.match(line.strip())]
    text = " ".join(lines) or raw
    words = _WORDS.findall(text)
    lowered = [word.casefold() for word in words]

    for index in range(len(words)):
        for topic in _CHAT_TOPICS:
            if index + len(topic) > len(words):
                continue
            if tuple(lowered[index:index + len(topic)]) != topic:
                continue
            before = [word for word in words[max(0, index - 3):index] if word.casefold() not in _CHAT_STOPWORDS]
            phrase = before[-2:] + words[index:index + len(topic)]
            if not before and index + len(topic) < len(words) and lowered[index + len(topic)] == "with":
                after = []
                for word in words[index + len(topic) + 1:index + len(topic) + 5]:
                    if word.casefold() in _CHAT_STOPWORDS:
                        break
                    after.append(word)
                    if len(after) == 2:
                        break
                if after:
                    phrase += ["with", *after]
            return derive_title(_title_case(phrase), fallback="New chat")

    keywords = [word for word in words if word.casefold() not in _CHAT_STOPWORDS]
    return derive_title(_title_case(keywords[:4]), fallback="New chat")


def _title_case(words: list[str]) -> str:
    return " ".join(
        word.upper() if word.casefold() in {"api", "ui", "ux", "crm"}
        else word.casefold() if index > 0 and word.casefold() == "with"
        else word.title()
        for index, word in enumerate(words)
    )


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
