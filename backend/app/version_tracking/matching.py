"""Deterministic and semantic requirement matching across canonical project snapshots."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.version_tracking.contracts import (
    CanonicalLedgerSnapshot,
    CanonicalRequirementSnapshot,
    DiagnosticScores,
    MatchMethod,
)


@dataclass
class MatchedPair:
    base: CanonicalRequirementSnapshot
    target: CanonicalRequirementSnapshot
    match_method: MatchMethod
    diagnostic_scores: DiagnosticScores | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class MatchingOutcome:
    matched: list[MatchedPair]
    unmatched_base: list[CanonicalRequirementSnapshot]
    unmatched_target: list[CanonicalRequirementSnapshot]
    ambiguous_pairs: list[MatchedPair] = field(default_factory=list)
    semantic_available: bool = False
    warnings: list[str] = field(default_factory=list)


def _exact_content_key(req: CanonicalRequirementSnapshot) -> tuple[str, str, str, str]:
    normalized = re.sub(r"\s+", " ", req.statement.casefold()).strip(" .")
    return (normalized, req.category.value, req.modality or "", req.polarity or "")


def exact_match_requirements(
    base: CanonicalLedgerSnapshot,
    target: CanonicalLedgerSnapshot,
) -> MatchingOutcome:
    """Match requirements deterministically by stable_id, explicit supersession, and unique exact content."""
    base_by_id = {r.stable_id: r for r in base.requirements}
    target_by_id = {r.stable_id: r for r in target.requirements}

    matched: list[MatchedPair] = []
    claimed_base: set[str] = set()
    claimed_target: set[str] = set()
    warnings: list[str] = []

    # 1. Identical stable_id (O(N) hash-map lookup)
    for sid, b_req in base_by_id.items():
        t_req = target_by_id.get(sid)
        if t_req is not None:
            matched.append(MatchedPair(base=b_req, target=t_req, match_method="stable_id"))
            claimed_base.add(sid)
            claimed_target.add(sid)

    # 2. Explicit validated supersession relationships
    for sid, b_req in base_by_id.items():
        if sid in claimed_base or not b_req.superseded_by:
            continue
        # Follow chain in target or base with cycle guard
        cur_id: str | None = b_req.superseded_by
        visited = {sid}
        while cur_id and cur_id not in target_by_id and cur_id in base_by_id and cur_id not in visited:
            visited.add(cur_id)
            cur_id = base_by_id[cur_id].superseded_by
        if cur_id and cur_id in target_by_id:
            if cur_id in claimed_target:
                warnings.append(f"Supersession target {cur_id} for {sid} was already matched.")
            else:
                matched.append(
                    MatchedPair(
                        base=b_req,
                        target=target_by_id[cur_id],
                        match_method="explicit_supersession",
                    )
                )
                claimed_base.add(sid)
                claimed_target.add(cur_id)

    # 3. Unique exact content match for remaining unmatched records
    base_by_key: dict[tuple[str, str, str, str], list[CanonicalRequirementSnapshot]] = {}
    target_by_key: dict[tuple[str, str, str, str], list[CanonicalRequirementSnapshot]] = {}
    for req in base.requirements:
        if req.stable_id not in claimed_base:
            base_by_key.setdefault(_exact_content_key(req), []).append(req)
    for req in target.requirements:
        if req.stable_id not in claimed_target:
            target_by_key.setdefault(_exact_content_key(req), []).append(req)

    for key, b_list in base_by_key.items():
        t_list = target_by_key.get(key, [])
        if len(b_list) == 1 and len(t_list) == 1:
            b_req, t_req = b_list[0], t_list[0]
            matched.append(MatchedPair(base=b_req, target=t_req, match_method="exact_content"))
            claimed_base.add(b_req.stable_id)
            claimed_target.add(t_req.stable_id)
        elif b_list and t_list:
            warnings.append(f"Ambiguous exact content match for '{b_list[0].statement}'; left for review.")

    unmatched_base = [r for r in base.requirements if r.stable_id not in claimed_base]
    unmatched_target = [r for r in target.requirements if r.stable_id not in claimed_target]
    return MatchingOutcome(
        matched=matched,
        unmatched_base=unmatched_base,
        unmatched_target=unmatched_target,
        warnings=warnings,
    )

import asyncio
import numpy as np

from app.analysis.semantic_models import EmbeddingModel, NLIModel, cosine

MAX_SEMANTIC_MATCH_ITEMS = 60
MAX_SEMANTIC_NLI_PAIRS = 40
SEMANTIC_TOP_K = 3
SIMILARITY_THRESHOLD = 0.65
ENTAILMENT_THRESHOLD = 0.72
CONTRADICTION_GUARD = 0.50
AMBIGUITY_MARGIN = 0.05


def _numbers(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"(?<![\w])\d+(?:[,.]\d+)*", text))


async def match_requirements(
    base: CanonicalLedgerSnapshot,
    target: CanonicalLedgerSnapshot,
    *,
    embedder: EmbeddingModel | None = None,
    nli: NLIModel | None = None,
    deadline: float = 4.0,
) -> MatchingOutcome:
    """Run deterministic matching first, then bounded semantic matching on remaining items."""
    outcome = exact_match_requirements(base, target)
    if not outcome.unmatched_base or not outcome.unmatched_target:
        outcome.semantic_available = embedder is not None and nli is not None
        return outcome
    if embedder is None or nli is None:
        outcome.semantic_available = False
        outcome.warnings.append("Semantic models unavailable; unmatched requirements could not be compared semantically.")
        return outcome

    u_base = outcome.unmatched_base[:MAX_SEMANTIC_MATCH_ITEMS]
    u_target = outcome.unmatched_target[:MAX_SEMANTIC_MATCH_ITEMS]
    if len(outcome.unmatched_base) > MAX_SEMANTIC_MATCH_ITEMS or len(outcome.unmatched_target) > MAX_SEMANTIC_MATCH_ITEMS:
        outcome.warnings.append("Unmatched requirement count exceeded semantic matching bound; excess items left unresolved.")

    try:
        texts = [r.statement for r in u_base] + [r.statement for r in u_target]
        vectors = await asyncio.wait_for(embedder.embed(texts, deadline), timeout=max(0.1, deadline))
        if vectors.shape[0] != len(texts):
            raise ValueError("Embedding count mismatch")
        base_vecs = vectors[: len(u_base)]
        target_vecs = vectors[len(u_base) :]

        candidate_pairs: list[tuple[int, int, float]] = []
        for i, b_req in enumerate(u_base):
            sims = cosine(np.asarray(base_vecs[i]), np.asarray(target_vecs))
            scored: list[tuple[int, float]] = []
            for j, t_req in enumerate(u_target):
                if b_req.category != t_req.category:
                    continue
                sim = float(sims[j])
                if sim >= SIMILARITY_THRESHOLD:
                    scored.append((j, sim))
            scored.sort(key=lambda item: item[1], reverse=True)
            for j, sim in scored[:SEMANTIC_TOP_K]:
                candidate_pairs.append((i, j, sim))

        candidate_pairs.sort(key=lambda item: item[2], reverse=True)
        candidate_pairs = candidate_pairs[:MAX_SEMANTIC_NLI_PAIRS]
        if not candidate_pairs:
            outcome.semantic_available = True
            return outcome

        nli_inputs: list[tuple[str, str]] = []
        for i, j, _ in candidate_pairs:
            nli_inputs.append((u_base[i].statement, u_target[j].statement))
            nli_inputs.append((u_target[j].statement, u_base[i].statement))

        nli_scores = await asyncio.wait_for(nli.predict(nli_inputs, deadline), timeout=max(0.1, deadline))
        if len(nli_scores) != len(nli_inputs):
            raise ValueError("NLI score count mismatch")
    except Exception:
        outcome.semantic_available = False
        outcome.warnings.append("Semantic matching timed out or failed; falling back to exact matching.")
        return outcome

    outcome.semantic_available = True

    # Evaluate each candidate pair
    scored_candidates: list[tuple[float, int, int, MatchMethod, DiagnosticScores]] = []
    for idx, (i, j, sim) in enumerate(candidate_pairs):
        fwd = nli_scores[2 * idx]
        bwd = nli_scores[2 * idx + 1]
        fwd_ent = float(fwd.get("entailment", 0.0))
        bwd_ent = float(bwd.get("entailment", 0.0))
        con_max = max(float(fwd.get("contradiction", 0.0)), float(bwd.get("contradiction", 0.0)))
        diag = DiagnosticScores(
            embedding_similarity=round(sim, 4),
            entailment_forward=round(fwd_ent, 4),
            entailment_backward=round(bwd_ent, 4),
            contradiction_max=round(con_max, 4),
        )
        b_req, t_req = u_base[i], u_target[j]
        same_numbers = _numbers(b_req.statement) == _numbers(t_req.statement)
        same_polarity = b_req.polarity == t_req.polarity
        if min(fwd_ent, bwd_ent) >= ENTAILMENT_THRESHOLD and con_max < CONTRADICTION_GUARD and same_numbers and same_polarity:
            method: MatchMethod = "semantic_equivalence"
            score = min(fwd_ent, bwd_ent) + 0.1 * sim
            scored_candidates.append((score, i, j, method, diag))
        elif max(fwd_ent, bwd_ent) >= ENTAILMENT_THRESHOLD and con_max < CONTRADICTION_GUARD and same_polarity:
            method = "semantic_clarification"
            score = max(fwd_ent, bwd_ent) * 0.9 + 0.1 * sim
            scored_candidates.append((score, i, j, method, diag))

    # Detect ambiguity / splits / merges before accepting 1-to-1 matches
    by_base: dict[int, list[tuple[float, int, int, MatchMethod, DiagnosticScores]]] = {}
    by_target: dict[int, list[tuple[float, int, int, MatchMethod, DiagnosticScores]]] = {}
    for item in scored_candidates:
        by_base.setdefault(item[1], []).append(item)
        by_target.setdefault(item[2], []).append(item)

    ambiguous_base: set[int] = set()
    ambiguous_target: set[int] = set()
    for i, items in by_base.items():
        if len(items) > 1:
            items_sorted = sorted(items, key=lambda x: x[0], reverse=True)
            if items_sorted[0][0] - items_sorted[1][0] <= AMBIGUITY_MARGIN:
                ambiguous_base.add(i)
    for j, items in by_target.items():
        if len(items) > 1:
            items_sorted = sorted(items, key=lambda x: x[0], reverse=True)
            if items_sorted[0][0] - items_sorted[1][0] <= AMBIGUITY_MARGIN:
                ambiguous_target.add(j)

    claimed_b: set[int] = set()
    claimed_t: set[int] = set()
    for score, i, j, method, diag in sorted(scored_candidates, key=lambda x: x[0], reverse=True):
        if i in ambiguous_base or j in ambiguous_target:
            outcome.ambiguous_pairs.append(
                MatchedPair(
                    base=u_base[i],
                    target=u_target[j],
                    match_method="unresolved",
                    diagnostic_scores=diag,
                    warnings=["Ambiguous semantic match (potential split/merge or competing candidates)."],
                )
            )
            claimed_b.add(i)
            claimed_t.add(j)
            continue
        if i in claimed_b or j in claimed_t:
            continue
        claimed_b.add(i)
        claimed_t.add(j)
        outcome.matched.append(
            MatchedPair(base=u_base[i], target=u_target[j], match_method=method, diagnostic_scores=diag)
        )

    matched_base_ids = {p.base.stable_id for p in outcome.matched} | {p.base.stable_id for p in outcome.ambiguous_pairs}
    matched_target_ids = {p.target.stable_id for p in outcome.matched} | {p.target.stable_id for p in outcome.ambiguous_pairs}
    outcome.unmatched_base = [r for r in outcome.unmatched_base if r.stable_id not in matched_base_ids]
    outcome.unmatched_target = [r for r in outcome.unmatched_target if r.stable_id not in matched_target_ids]
    return outcome
