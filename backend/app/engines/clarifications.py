"""TOPSIS ranking of clarification questions.

The algorithm follows the standard five steps:

1. Build a decision matrix of questions × criteria.
2. Vector-normalise each column.
3. Multiply by the weight vector (normalised to sum to 1).
4. Compute positive and negative ideal solutions per column.
5. Rank by relative closeness to the positive ideal.

Scoring rubric (each criterion is 0.0–1.0, higher is more important to answer
first):

- business_impact: Confirmed deliverables depending on this answer. A missing
  deliverable or budget scores high. A stylistic preference scores low.
- dependency_blocking: How many other requirements or implementation steps the
  question blocks. Approximated by the number of linked requirement ids.
- urgency: Signals from the request text (deadline, ASAP, launch window).
- scope_ambiguity: Whether the question stems from an Unclear or Missing
  decision. Conflicts score highest, Missing scopes next, Unclear last.
- rework_risk: How expensive guessing the answer and reversing later would be
  (payment flow or deliverables rank high; copy choices rank low).
"""

import math
from dataclasses import dataclass

from app.engines.contracts import (
    ClarificationRankingInput,
    ClarificationRankingResult,
    ClarificationWeights,
    RankedClarification,
)
from app.schemas import ClarificationQuestion, ExtractedRequirement, RequirementStatus


CRITERIA = ("business_impact", "dependency_blocking", "urgency", "scope_ambiguity", "rework_risk")


@dataclass(frozen=True)
class _ScoredQuestion:
    question: ClarificationQuestion
    scores: dict[str, float]


_HIGH_IMPACT_HINTS = ("budget", "deliver", "scope", "deadline", "payment", "launch", "page list")
_HIGH_REWORK_HINTS = ("payment", "deliver", "scope", "page list", "booking", "data")
_URGENCY_WORDS = ("asap", "soon", "urgent", "immediately", "now", "this week")


def _business_impact(question: ClarificationQuestion, requirements_by_id: dict[str, ExtractedRequirement]) -> float:
    lower = question.question.casefold()
    score = 0.5 if question.blocking else 0.25
    if any(hint in lower for hint in _HIGH_IMPACT_HINTS):
        score += 0.35
    for req_id in question.requirement_ids:
        req = requirements_by_id.get(req_id)
        if req is None:
            continue
        if req.category.value in {"deliverable", "constraint", "deadline"}:
            score += 0.1
            break
    return min(1.0, score)


def _dependency_blocking(question: ClarificationQuestion) -> float:
    count = len(question.requirement_ids)
    if count <= 0:
        return 0.1
    return min(1.0, 0.2 + 0.2 * count)


def _urgency(question: ClarificationQuestion, requirements_by_id: dict[str, ExtractedRequirement], source_text: str) -> float:
    lower_text = source_text.casefold()
    score = 0.3
    if any(word in lower_text for word in _URGENCY_WORDS):
        score += 0.4
    for req_id in question.requirement_ids:
        req = requirements_by_id.get(req_id)
        if req is None:
            continue
        if req.category.value == "deadline":
            score += 0.3
            break
    if "delivery date" in question.question.casefold() or "deadline" in question.question.casefold():
        score += 0.2
    return min(1.0, score)


def _scope_ambiguity(question: ClarificationQuestion) -> float:
    return {"conflict": 1.0, "missing": 0.7, "unclear": 0.5}.get(question.ambiguity, 0.5)


def _rework_risk(question: ClarificationQuestion) -> float:
    lower = question.question.casefold()
    score = 0.3
    if any(hint in lower for hint in _HIGH_REWORK_HINTS):
        score += 0.4
    if question.blocking:
        score += 0.2
    return min(1.0, score)


def _score_questions(input_: ClarificationRankingInput, source_text: str = "") -> list[_ScoredQuestion]:
    requirements_by_id = {req.id: req for req in input_.requirements}
    scored: list[_ScoredQuestion] = []
    for question in input_.questions:
        scores = {
            "business_impact": _business_impact(question, requirements_by_id),
            "dependency_blocking": _dependency_blocking(question),
            "urgency": _urgency(question, requirements_by_id, source_text),
            "scope_ambiguity": _scope_ambiguity(question),
            "rework_risk": _rework_risk(question),
        }
        scored.append(_ScoredQuestion(question=question, scores=scores))
    return scored


def _normalise_weights(weights: ClarificationWeights) -> dict[str, float]:
    raw = weights.model_dump()
    total = sum(raw.values())
    if total <= 0:
        raise ValueError("ClarificationWeights must have at least one positive value")
    return {key: value / total for key, value in raw.items()}


def _category(score: float) -> str:
    if score >= 0.7:
        return "high"
    if score >= 0.4:
        return "medium"
    return "low"


def _explain(scored: _ScoredQuestion, weights: dict[str, float]) -> str:
    contributions = sorted(
        ((name, scored.scores[name] * weights[name]) for name in CRITERIA),
        key=lambda item: item[1], reverse=True,
    )
    top = ", ".join(f"{name.replace('_', ' ')} ({contribution:.2f})" for name, contribution in contributions[:3])
    return f"Top contributing criteria: {top}."


def rank_clarifications(input_: ClarificationRankingInput, source_text: str = "") -> ClarificationRankingResult:
    """Deterministic TOPSIS ranking. Uses no Gemini call.

    `source_text` is optional context that influences urgency scoring.
    """
    warnings: list[str] = []
    weights = _normalise_weights(input_.weights)
    scored = _score_questions(input_, source_text)
    if not scored:
        return ClarificationRankingResult(ranked=[], warnings=warnings)

    # Single-question shortcut: closeness is 1.0 by convention; no PIS/NIS to compare against.
    if len(scored) == 1:
        only = scored[0]
        return ClarificationRankingResult(
            ranked=[RankedClarification(
                question_id=only.question.id, question=only.question.question, rank=1, score=1.0,
                criterion_scores=only.scores, weights=weights, priority_category=_category(1.0),
                explanation="Single question; ranking is trivially first.",
            )],
            warnings=warnings,
        )

    # Vector normalisation per column, with zero-column guard.
    norms: dict[str, float] = {}
    for name in CRITERIA:
        norms[name] = math.sqrt(sum(item.scores[name] ** 2 for item in scored))
    weighted: list[dict[str, float]] = []
    for item in scored:
        row: dict[str, float] = {}
        for name in CRITERIA:
            if norms[name] == 0:
                row[name] = 0.0
            else:
                row[name] = (item.scores[name] / norms[name]) * weights[name]
        weighted.append(row)
    constant_cols = [
        name for name in CRITERIA
        if max(row[name] for row in weighted) == min(row[name] for row in weighted)
    ]
    if constant_cols:
        warnings.append(
            "Zero variance for criteria: " + ", ".join(constant_cols) + "; they do not influence ranking."
        )

    pis = {name: max(row[name] for row in weighted) for name in CRITERIA}
    nis = {name: min(row[name] for row in weighted) for name in CRITERIA}
    closeness: list[float] = []
    for row in weighted:
        d_plus = math.sqrt(sum((row[name] - pis[name]) ** 2 for name in CRITERIA))
        d_minus = math.sqrt(sum((row[name] - nis[name]) ** 2 for name in CRITERIA))
        if d_plus + d_minus == 0:
            closeness.append(0.5)
        else:
            closeness.append(d_minus / (d_plus + d_minus))
    if len({round(score, 6) for score in closeness}) == 1:
        warnings.append("All questions received identical TOPSIS scores; order falls back to input order.")

    order = sorted(
        range(len(scored)),
        key=lambda index: (-closeness[index], scored[index].question.priority, index),
    )
    ranked: list[RankedClarification] = []
    for rank, index in enumerate(order, 1):
        ranked.append(RankedClarification(
            question_id=scored[index].question.id,
            question=scored[index].question.question,
            rank=rank,
            score=max(0.0, min(1.0, closeness[index])),
            criterion_scores=scored[index].scores,
            weights=weights,
            priority_category=_category(closeness[index]),
            explanation=_explain(scored[index], weights),
        ))
    return ClarificationRankingResult(ranked=ranked, warnings=warnings)


def rerank_clarifications(
    previous: list[ClarificationQuestion],
    requirements: list[ExtractedRequirement],
    weights: ClarificationWeights,
    source_text: str = "",
) -> ClarificationRankingResult:
    """Reuse existing questions with a new weight vector; no Gemini call."""
    return rank_clarifications(
        ClarificationRankingInput(questions=previous, requirements=requirements, weights=weights),
        source_text=source_text,
    )
