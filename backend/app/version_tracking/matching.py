"""Conservative one-to-one requirement alignment."""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from app.analysis.semantic_models import EmbeddingModel, NLIModel, cosine
from app.version_tracking.snapshots import SnapshotRequirement

MAX_SEMANTIC_PAIRS = 256


@dataclass(frozen=True)
class Match:
    base: SnapshotRequirement
    target: SnapshotRequirement
    method: str
    similarity: float | None = None


def _numbers(value: str) -> tuple[str, ...]:
    return tuple(re.findall(r"(?<!\w)\d+(?:[,.]\d+)*", value))


def _exact_key(item: SnapshotRequirement) -> tuple:
    return (" ".join(item.statement.casefold().split()), item.category, item.modality, item.polarity)


def _subject_tokens(statement: str) -> set[str]:
    stop = {"able", "an", "and", "be", "for", "have", "in", "is", "must", "need", "online",
            "place", "required", "should", "the", "through", "to", "with"}
    aliases = {"customers": "customer", "orders": "order", "ordering": "order", "ordered": "order",
               "products": "product", "users": "user"}
    return {aliases.get(word, word) for word in re.findall(r"[a-z]+", statement.casefold())
            if len(word) > 2 and word not in stop}


def _plausible_unmatched(old: dict[str, SnapshotRequirement], new: dict[str, SnapshotRequirement]) -> set[str]:
    plausible = set()
    for a in old.values():
        for b in new.values():
            if a.category != b.category:
                continue
            left, right = _subject_tokens(a.statement), _subject_tokens(b.statement)
            if left and right and len(left & right) / len(left | right) >= 0.25:
                plausible.update((a.stable_id, b.stable_id))
    return plausible


async def align_requirements(base: list[SnapshotRequirement], target: list[SnapshotRequirement],
                             embedder: EmbeddingModel | None = None, nli: NLIModel | None = None,
                             deadline: float = 4.0, similarity_threshold: float = 0.78,
                             top_k: int = 4, entailment_threshold: float = 0.72) -> tuple[list[Match], list[SnapshotRequirement],
                                                               list[SnapshotRequirement], str, list[str], set[str]]:
    old = {item.stable_id: item for item in base}
    new = {item.stable_id: item for item in target}
    matches: list[Match] = []
    replacement_ids: set[str] = set()
    for key in sorted(old.keys() & new.keys()):
        current = new[key]
        if (current.lifecycle == "superseded" and current.superseded_by in new and
                current.superseded_by not in old and current.superseded_by not in replacement_ids):
            replacement_ids.add(current.superseded_by)
            matches.append(Match(old[key], new[current.superseded_by], "explicit_supersession"))
        else:
            matches.append(Match(old[key], current, "stable_id"))
    old_left = {key: item for key, item in old.items() if key not in new}
    new_left = {key: item for key, item in new.items() if key not in old and key not in replacement_ids}

    for key, item in list(old_left.items()):
        if item.superseded_by in new_left:
            replacement = new_left.pop(item.superseded_by)
            matches.append(Match(item, replacement, "explicit_supersession"))
            del old_left[key]
    for key, item in list(new_left.items()):
        predecessors = [candidate for candidate in old_left.values() if candidate.superseded_by == key]
        if len(predecessors) == 1:
            predecessor = predecessors[0]
            matches.append(Match(predecessor, item, "explicit_supersession"))
            del old_left[predecessor.stable_id]
            del new_left[key]

    old_by_key: dict[tuple, list[SnapshotRequirement]] = {}
    new_by_key: dict[tuple, list[SnapshotRequirement]] = {}
    for item in old_left.values():
        old_by_key.setdefault(_exact_key(item), []).append(item)
    for item in new_left.values():
        new_by_key.setdefault(_exact_key(item), []).append(item)
    for key in sorted(old_by_key, key=str):
        if len(old_by_key[key]) == len(new_by_key.get(key, [])) == 1:
            a, b = old_by_key[key][0], new_by_key[key][0]
            matches.append(Match(a, b, "exact_content"))
            del old_left[a.stable_id]
            del new_left[b.stable_id]

    warnings: list[str] = []
    uncertain: set[str] = set()
    if not old_left or not new_left:
        return matches, list(old_left.values()), list(new_left.values()), "off" if embedder is None or nli is None else "available", warnings, uncertain
    if embedder is None or nli is None:
        uncertain = _plausible_unmatched(old_left, new_left)
        if uncertain:
            warnings.append("Plausible unmatched requirements need semantic review; local models are off.")
        return matches, list(old_left.values()), list(new_left.values()), "off", warnings, uncertain
    if len(old_left) * len(new_left) > MAX_SEMANTIC_PAIRS:
        warnings.append("Semantic candidate bound reached; unmatched requirements remain unmatched.")
        return matches, list(old_left.values()), list(new_left.values()), "bounded", warnings, _plausible_unmatched(old_left, new_left)

    a_items, b_items = list(old_left.values()), list(new_left.values())
    try:
        vectors = np.asarray(await embedder.embed([item.statement for item in a_items + b_items], deadline))
        if vectors.shape[0] != len(a_items) + len(b_items):
            raise ValueError("Embedding result count mismatch")
        candidates: list[tuple[float, int, int]] = []
        for i, item in enumerate(a_items):
            scores = cosine(vectors[i], vectors[len(a_items):])
            ranked = sorted(enumerate(scores), key=lambda pair: -float(pair[1]))[:top_k]
            for j, score in ranked:
                other = b_items[j]
                left, right = _subject_tokens(item.statement), _subject_tokens(other.statement)
                subject_compatible = bool(left and right and len(left & right) / len(left | right) >= 0.25)
                if (score >= similarity_threshold and subject_compatible and item.category == other.category and
                        item.polarity == other.polarity and item.modality == other.modality and
                        _numbers(item.statement) == _numbers(other.statement)):
                    candidates.append((float(score), i, j))
        candidates.sort(key=lambda row: (-row[0], row[1], row[2]))
        pairs = [(a_items[i].statement, b_items[j].statement) for _, i, j in candidates]
        pairs += [(b_items[j].statement, a_items[i].statement) for _, i, j in candidates]
        predictions = await nli.predict(pairs, deadline) if pairs else []
        count = len(candidates)
        used_a: set[int] = set()
        used_b: set[int] = set()
        for index, (score, i, j) in enumerate(candidates):
            if i in used_a or j in used_b:
                continue
            forward, backward = predictions[index], predictions[index + count]
            if max(forward.get("contradiction", 0), backward.get("contradiction", 0)) >= 0.5:
                continue
            equivalent = min(forward.get("entailment", 0), backward.get("entailment", 0)) >= entailment_threshold
            clarified = max(forward.get("entailment", 0), backward.get("entailment", 0)) >= max(0.78, entailment_threshold)
            if not equivalent and not clarified:
                uncertain.update((a_items[i].stable_id, b_items[j].stable_id))
                continue
            competing = [value for value, x, y in candidates if (x == i or y == j) and (x, y) != (i, j)
                         and value >= score - 0.03]
            if competing:
                uncertain.update((a_items[i].stable_id, b_items[j].stable_id))
                continue
            method = "semantic_equivalence" if equivalent else "semantic_clarification"
            matches.append(Match(a_items[i], b_items[j], method, score))
            used_a.add(i)
            used_b.add(j)
        for match in matches:
            old_left.pop(match.base.stable_id, None)
            new_left.pop(match.target.stable_id, None)
        uncertain &= set(old_left) | set(new_left)
        if uncertain:
            warnings.append("Ambiguous or inconclusive semantic candidates remain uncertain.")
        return matches, list(old_left.values()), list(new_left.values()), "available", warnings, uncertain
    except TimeoutError:
        warnings.append("Semantic inference timed out; exact comparison remains available.")
        return matches, list(old_left.values()), list(new_left.values()), "timed_out", warnings, _plausible_unmatched(old_left, new_left)
    except Exception:
        warnings.append("Semantic models unavailable; exact comparison remains available.")
        return matches, list(old_left.values()), list(new_left.values()), "unavailable", warnings, _plausible_unmatched(old_left, new_left)
