"""Stable-id resolution for requirements across analysis runs.

Each new requirement from an analysis is matched against the project's prior
requirements by casefold-normalised statement (phase-1 heuristic, cheap and
deterministic). When a match wins, the new requirement inherits the prior
id so the frontend can diff status transitions (confirmed → unclear, etc.).

A richer version should swap the match function for cosine similarity over
sentence embeddings; the public shape here does not change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas import ExtractedRequirement, RequirementStatus


_PUNCT = re.compile(r"[^a-z0-9 ]+")


def _key(statement: str) -> str:
    return _PUNCT.sub(" ", statement.casefold()).strip()


@dataclass(frozen=True)
class RequirementDiff:
    unchanged: list[ExtractedRequirement]
    status_changed: list[tuple[ExtractedRequirement, RequirementStatus]]  # (new, prior_status)
    added: list[ExtractedRequirement]
    removed: list[ExtractedRequirement]


def resolve_ids(
    current: list[ExtractedRequirement],
    prior: list[ExtractedRequirement],
) -> tuple[list[ExtractedRequirement], RequirementDiff]:
    """Carry stable ids forward; report a status-level diff.

    Returns the current requirements rewritten with prior ids where a prior
    match existed, plus a RequirementDiff describing the transitions.
    """
    prior_by_key = {_key(req.statement): req for req in prior}
    rewritten: list[ExtractedRequirement] = []
    unchanged: list[ExtractedRequirement] = []
    status_changed: list[tuple[ExtractedRequirement, RequirementStatus]] = []
    matched_prior_ids: set[str] = set()
    for req in current:
        match = prior_by_key.get(_key(req.statement))
        if match is None:
            rewritten.append(req)
            continue
        matched_prior_ids.add(match.id)
        if match.id != req.id:
            req = req.model_copy(update={"id": match.id})
        rewritten.append(req)
        if match.status == req.status:
            unchanged.append(req)
        else:
            status_changed.append((req, match.status))
    added = [req for req in rewritten if _key(req.statement) not in prior_by_key]
    removed = [req for req in prior if req.id not in matched_prior_ids and _key(req.statement) not in {_key(r.statement) for r in current}]
    return rewritten, RequirementDiff(
        unchanged=unchanged,
        status_changed=status_changed,
        added=added,
        removed=removed,
    )
