"""Read-only contradiction and conflict detection for canonical project snapshots."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import numpy as np

from app.analysis.semantic_models import EmbeddingModel, NLIModel, cosine
from app.version_tracking.contracts import (
    CanonicalLedgerSnapshot,
    CanonicalRequirementSnapshot,
    ConflictItem,
    DiagnosticScores,
    RequirementChange,
)

MAX_CONFLICT_NLI_PAIRS = 20
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "must", "should", "could",
    "would", "have", "need", "required", "optional", "preferred", "support", "system",
    "application", "project", "use", "using", "only", "both", "not", "all",
}
_UNITS_RE = re.compile(r"\b(INR|USD|EUR|GBP|CAD|AUD|pages|users|seats|days|weeks|months|years)\b", re.IGNORECASE)
_NUMS_RE = re.compile(r"(?<![\w])\d+(?:[,.]\d+)*")


def _subject_tokens(text: str) -> set[str]:
    words = set(re.findall(r"[a-z]{3,}", text.casefold()))
    return words - _STOPWORDS


def _units(text: str) -> set[str]:
    return {m.upper() for m in _UNITS_RE.findall(text)}


def _nums(text: str) -> list[float]:
    out: list[float] = []
    for raw in _NUMS_RE.findall(text):
        try:
            out.append(float(raw.replace(",", "")))
        except ValueError:
            continue
    return out


def _compatible_non_conflict(a: CanonicalRequirementSnapshot, b: CanonicalRequirementSnapshot) -> bool:
    """Return True when two requirements are clearly compatible (different roles, platforms, or modalities)."""
    a_low, b_low = a.statement.casefold(), b.statement.casefold()
    # Different platforms (mobile vs desktop)
    if ("mobile" in a_low and "desktop" in b_low) or ("desktop" in a_low and "mobile" in b_low):
        return True
    # Persistent storage vs caching roles
    if ("storage" in a_low and "cach" in b_low) or ("cach" in a_low and "storage" in b_low):
        return True
    # Preferred vs mandatory/required
    if {a.modality, b.modality} == {"preferred", "required"}:
        return True
    # Optional sub-feature alongside required capability (both positive)
    if a.polarity == b.polarity == "positive" and {a.modality, b.modality} == {"optional", "required"}:
        return True
    # Different explicit units/currencies
    u_a, u_b = _units(a.statement), _units(b.statement)
    if u_a and u_b and not (u_a & u_b):
        return True
    return False


async def detect_conflicts(
    *,
    base: CanonicalLedgerSnapshot,
    target: CanonicalLedgerSnapshot,
    changes: list[RequirementChange],
    embedder: EmbeddingModel | None = None,
    nli: NLIModel | None = None,
    deadline: float = 4.0,
) -> list[ConflictItem]:
    """Detect unresolved conflicts while distinguishing intentional revisions and supersessions."""
    target_by_id = {r.stable_id: r for r in target.requirements}
    conflicts: list[ConflictItem] = []
    seen_pairs: set[tuple[str, str]] = set()
    idx = 1

    def _pair_key(id1: str, id2: str) -> tuple[str, str]:
        return (id1, id2) if id1 <= id2 else (id2, id1)

    # 1. Recorded conflicts from canonical target records
    for req in target.requirements:
        for other_id in req.conflicts_with:
            other = target_by_id.get(other_id)
            if other is None:
                continue
            pk = _pair_key(req.stable_id, other_id)
            if pk in seen_pairs:
                continue
            seen_pairs.add(pk)
            if req.lifecycle in {"superseded", "rejected"} or other.lifecycle in {"superseded", "rejected"}:
                conflicts.append(
                    ConflictItem(
                        conflict_id=f"conf-{idx}",
                        requirement_ids=[req.stable_id, other_id],
                        base_requirement_id=other_id,
                        target_requirement_id=req.stable_id,
                        conflict_type="resolved_conflict",
                        status="resolved",
                        reason=f"Earlier conflict between {req.stable_id} and {other_id} was resolved.",
                        evidence=[*req.evidence, *other.evidence],
                        resolution_reference=req.superseded_by or other.superseded_by,
                        review_recommended=False,
                    )
                )
            else:
                conflicts.append(
                    ConflictItem(
                        conflict_id=f"conf-{idx}",
                        requirement_ids=[req.stable_id, other_id],
                        base_requirement_id=other_id,
                        target_requirement_id=req.stable_id,
                        conflict_type="recorded_conflict",
                        status="unresolved",
                        reason=req.review_reason or f"Recorded conflict between '{req.statement}' and '{other.statement}'.",
                        evidence=[*req.evidence, *other.evidence],
                        review_recommended=True,
                    )
                )
            idx += 1

    # 2. Deterministic incompatibilities among coexisting active/review requirements in target
    coexisting = [r for r in target.requirements if r.lifecycle in {"active", "review"}]
    candidate_nli_pairs: list[tuple[CanonicalRequirementSnapshot, CanonicalRequirementSnapshot]] = []

    for i in range(len(coexisting)):
        for j in range(i + 1, len(coexisting)):
            a, b = coexisting[i], coexisting[j]
            pk = _pair_key(a.stable_id, b.stable_id)
            if pk in seen_pairs:
                continue
            if a.category != b.category:
                continue
            if _compatible_non_conflict(a, b):
                continue
            tok_a, tok_b = _subject_tokens(a.statement), _subject_tokens(b.statement)
            overlap = tok_a & tok_b
            if not overlap:
                continue

            # Negated capability on same subject
            if a.polarity != b.polarity and len(overlap) >= 2:
                seen_pairs.add(pk)
                conflicts.append(
                    ConflictItem(
                        conflict_id=f"conf-{idx}",
                        requirement_ids=[a.stable_id, b.stable_id],
                        base_requirement_id=a.stable_id,
                        target_requirement_id=b.stable_id,
                        conflict_type="deterministic_incompatibility",
                        status="unresolved",
                        reason=f"Conflicting polarity on '{', '.join(sorted(overlap)[:3])}': '{a.statement}' vs '{b.statement}'.",
                        evidence=[*a.evidence, *b.evidence],
                        review_recommended=True,
                    )
                )
                idx += 1
                continue

            # Incompatible numeric bounds with same unit
            nums_a, nums_b = _nums(a.statement), _nums(b.statement)
            u_a, u_b = _units(a.statement), _units(b.statement)
            if nums_a and nums_b and (u_a == u_b) and nums_a != nums_b and len(overlap) >= 1:
                a_low, b_low = a.statement.casefold(), b.statement.casefold()
                incompatible_bounds = (
                    ("maximum" in a_low and "minimum" in b_low and nums_a[0] < nums_b[0])
                    or ("minimum" in a_low and "maximum" in b_low and nums_b[0] < nums_a[0])
                    or ("maximum" in a_low and "maximum" in b_low)
                    or ("minimum" in a_low and "minimum" in b_low)
                )
                if incompatible_bounds:
                    seen_pairs.add(pk)
                    conflicts.append(
                        ConflictItem(
                            conflict_id=f"conf-{idx}",
                            requirement_ids=[a.stable_id, b.stable_id],
                            base_requirement_id=a.stable_id,
                            target_requirement_id=b.stable_id,
                            conflict_type="deterministic_incompatibility",
                            status="unresolved",
                            reason=f"Incompatible numeric constraints: '{a.statement}' vs '{b.statement}'.",
                            evidence=[*a.evidence, *b.evidence],
                            review_recommended=True,
                        )
                    )
                    idx += 1
                    continue

            if len(candidate_nli_pairs) < MAX_CONFLICT_NLI_PAIRS:
                candidate_nli_pairs.append((a, b))

    # 3. Bounded semantic contradiction check on remaining coexisting candidates
    if embedder is not None and nli is not None and candidate_nli_pairs:
        try:
            nli_inputs = [(a.statement, b.statement) for a, b in candidate_nli_pairs]
            scores = await asyncio.wait_for(nli.predict(nli_inputs, deadline), timeout=max(0.1, deadline))
            for (a, b), sc in zip(candidate_nli_pairs, scores):
                con = float(sc.get("contradiction", 0.0))
                if con >= 0.72:
                    pk = _pair_key(a.stable_id, b.stable_id)
                    if pk in seen_pairs:
                        continue
                    seen_pairs.add(pk)
                    conflicts.append(
                        ConflictItem(
                            conflict_id=f"conf-{idx}",
                            requirement_ids=[a.stable_id, b.stable_id],
                            base_requirement_id=a.stable_id,
                            target_requirement_id=b.stable_id,
                            conflict_type="semantic_contradiction",
                            status="needs_review",
                            reason=f"Potential semantic contradiction between '{a.statement}' and '{b.statement}'.",
                            evidence=[*a.evidence, *b.evidence],
                            review_recommended=True,
                            diagnostic_scores=DiagnosticScores(contradiction_max=round(con, 4)),
                        )
                    )
                    idx += 1
        except Exception:
            pass

    return conflicts
