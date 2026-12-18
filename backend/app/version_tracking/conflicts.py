"""Evidence-gated conflict reporting from explicit ledger relationships."""

from __future__ import annotations

import re
import numpy as np

from app.analysis.semantic_models import EmbeddingModel, NLIModel, cosine

from app.version_tracking.contracts import PotentialConflict, RequirementChange
from app.version_tracking.snapshots import CanonicalSnapshot

MAX_CONFLICT_PAIRS = 128
_STOP = {"a", "an", "and", "be", "by", "for", "in", "is", "must", "need", "required", "the", "to", "use", "with"}


def _subject_tokens(statement: str) -> set[str]:
    return {word for word in re.findall(r"[a-z]+", statement.casefold()) if word not in _STOP and len(word) > 2}


def _unit(statement: str) -> str | None:
    match = re.search(r"\b(?:inr|usd|eur|gbp|days?|hours?|percent)\b|[%$₹€£]", statement.casefold())
    return match.group() if match else None


def _compatible_bounds(left: str, right: str) -> bool:
    def bound(statement: str):
        lowered = statement.casefold()
        number = re.search(r"(?<!\w)\d+(?:[,.]\d+)*", lowered)
        if number is None:
            return None
        value = float(number.group().replace(",", ""))
        if re.search(r"\b(?:maximum|max|at most|no more than|under|below)\b", lowered):
            return "upper", value
        if re.search(r"\b(?:minimum|min|at least|no less than|over|above)\b", lowered):
            return "lower", value
        return None
    a, b = bound(left), bound(right)
    if not a or not b:
        return False
    if a[0] == b[0]:
        return True
    lower, upper = (a, b) if a[0] == "lower" else (b, a)
    return lower[1] <= upper[1]


def detect_conflicts(base: CanonicalSnapshot, target: CanonicalSnapshot,
                     changes: list[RequirementChange]) -> list[PotentialConflict]:
    current = {item.stable_id: item for item in target.requirements}
    previous = {item.stable_id: item for item in base.requirements}
    result: list[PotentialConflict] = []
    seen: set[tuple[str, str]] = set()
    for item in target.requirements:
        for related_id in item.conflicts_with:
            related = current[related_id]
            key = tuple(sorted((item.stable_id, related_id)))
            if key in seen:
                continue
            seen.add(key)
            if not item.evidence or not related.evidence:
                classification = "uncertain"
                reason = "Ledger relationship lacks evidence on one or both sides."
            elif item.lifecycle in {"rejected", "superseded"} or related.lifecycle in {"rejected", "superseded"}:
                classification = "resolved"
                reason = "An owner review or revision made one requirement inactive."
            elif item.lifecycle == "review" or related.lifecycle == "review":
                classification = "unresolved"
                reason = "The ledger marks these evidenced requirements as a potential scope conflict needing review."
            else:
                classification = "uncertain"
                reason = "The ledger links these requirements, but neither is awaiting review."
            result.append(PotentialConflict(
                id=f"ledger:{key[0]}:{key[1]}", source="ledger",
                base_requirement_id=item.stable_id if item.stable_id in previous else None,
                target_requirement_id=item.stable_id, related_requirement_id=related_id,
                classification=classification, explanation=reason,
                review_recommended=classification in {"unresolved", "uncertain"},
                evidence=[e.model_dump(mode="json") for e in item.evidence + related.evidence],
            ))
    for change in changes:
        if change.match_method != "explicit_supersession" or change.base is None or change.target is None:
            continue
        if change.base.evidence and change.target.evidence:
            result.append(PotentialConflict(
                id=f"revision:{change.base.stable_id}:{change.target.stable_id}", source="revision",
                base_requirement_id=change.base.stable_id,
                target_requirement_id=change.target.stable_id,
                related_requirement_id=change.base.stable_id,
                classification="intentional_revision",
                explanation="The ledger explicitly supersedes the earlier requirement.",
                evidence=[e.model_dump(mode="json") for e in change.base.evidence + change.target.evidence],
            ))
    for predecessor in target.requirements:
        if predecessor.lifecycle != "superseded" or predecessor.superseded_by not in current:
            continue
        replacement = current[predecessor.superseded_by]
        if predecessor.stable_id not in previous or not predecessor.evidence or not replacement.evidence:
            continue
        if any(item.classification == "intentional_revision" and
               item.target_requirement_id == replacement.stable_id for item in result):
            continue
        result.append(PotentialConflict(
            id=f"revision:{predecessor.stable_id}:{replacement.stable_id}", source="revision",
            base_requirement_id=predecessor.stable_id,
            target_requirement_id=replacement.stable_id,
            related_requirement_id=predecessor.stable_id,
            classification="intentional_revision",
            explanation="The target ledger explicitly supersedes the earlier requirement.",
            evidence=[e.model_dump(mode="json") for e in predecessor.evidence + replacement.evidence],
        ))
    return result


async def detect_semantic_conflicts(target: CanonicalSnapshot, existing: list[PotentialConflict],
                                    embedder: EmbeddingModel | None, nli: NLIModel | None,
                                    deadline: float, similarity_threshold: float = 0.65,
                                    nli_threshold: float = 0.75) -> tuple[list[PotentialConflict], str | None]:
    if embedder is None or nli is None:
        return [], None
    eligible = [item for item in target.requirements if item.lifecycle in {"active", "review"}
                and item.status == "confirmed" and (item.verification or {}).get("state") == "supported"
                and item.modality in {"required", "prohibited"} and item.evidence]
    if len(eligible) < 2:
        return [], None
    linked = {tuple(sorted((item.target_requirement_id, item.related_requirement_id))) for item in existing}
    candidates = []
    for index, left in enumerate(eligible):
        for right in eligible[index + 1:]:
            if left.category != right.category or left.stable_id == right.stable_id:
                continue
            pair = tuple(sorted((left.stable_id, right.stable_id)))
            if pair in linked or left.superseded_by == right.stable_id or right.superseded_by == left.stable_id:
                continue
            if _unit(left.statement) != _unit(right.statement) or _compatible_bounds(left.statement, right.statement):
                continue
            a, b = _subject_tokens(left.statement), _subject_tokens(right.statement)
            if a and b and len(a & b) / len(a | b) >= 0.45:
                candidates.append((left, right))
                if len(candidates) > MAX_CONFLICT_PAIRS:
                    return [], "Semantic conflict candidate bound reached."
    if not candidates:
        return [], None
    try:
        vectors = np.asarray(await embedder.embed([item.statement for item in eligible], deadline))
        if vectors.shape[0] != len(eligible):
            raise ValueError("Embedding result count mismatch")
        positions = {item.stable_id: index for index, item in enumerate(eligible)}
        likely = [(left, right) for left, right in candidates
                  if cosine(vectors[positions[left.stable_id]], vectors[positions[right.stable_id]:positions[right.stable_id] + 1])[0] >= similarity_threshold]
        pairs = [(left.statement, right.statement) for left, right in likely]
        pairs += [(right.statement, left.statement) for left, right in likely]
        predictions = await nli.predict(pairs, deadline) if pairs else []
        found = []
        for index, (left, right) in enumerate(likely):
            forward, backward = predictions[index], predictions[index + len(likely)]
            if max(forward.get("contradiction", 0), backward.get("contradiction", 0)) < nli_threshold:
                continue
            found.append(PotentialConflict(
                id=f"semantic:{min(left.stable_id, right.stable_id)}:{max(left.stable_id, right.stable_id)}",
                source="semantic", review_recommended=True,
                target_requirement_id=left.stable_id, related_requirement_id=right.stable_id,
                classification="unresolved", explanation="Local NLI found opposing, evidenced commitments on a shared subject; review required.",
                evidence=[e.model_dump(mode="json") for e in left.evidence + right.evidence],
            ))
        return found, None
    except Exception:
        return [], "Semantic conflict inference unavailable; explicit ledger conflicts remain visible."
