"""Merge extraction questions with verified gaps without another provider call."""

import re
import numpy as np

from app.analysis.question_specs import ensure_question_answer_spec
from app.analysis.questions import generate_questions
from app.analysis.semantic_models import EmbeddingModel, cosine
from app.schemas import ClarificationQuestion, ExtractedRequirement, VerificationReport


def final_questions(requirements: list[ExtractedRequirement], candidates: list[ClarificationQuestion],
                    report: VerificationReport) -> list[ClarificationQuestion]:
    by_id = {req.id: req for req in requirements}
    generated = generate_questions(requirements)
    additions: list[ClarificationQuestion] = []
    for req in requirements:
        state = (req.verification or {}).get("state")
        if state not in {"contradicted", "unsupported", "uncertain"}:
            continue
        additions.append(ClarificationQuestion(
            id=f"review-{req.id}", question=f"Can you confirm the intended requirement: {req.statement.rstrip('.')}?",
            priority=1 if state == "contradicted" else 2, requirement_ids=[req.id],
            reason=f"Verification marked this extracted claim as {state}; review the cited source wording.",
            ambiguity="conflict" if state == "contradicted" else "unclear", blocking=True,
        ))
    for index, finding in enumerate(report.coverage_findings, 1):
        if finding.state != "potential_omission":
            continue
        additions.append(ClarificationQuestion(
            id=f"omission-{index}", question=f"Should this source request be included in scope: {finding.source_quote.rstrip('.')}?",
            priority=2, requirement_ids=[rid for rid in finding.matched_requirement_ids if rid in by_id],
            reason="This source clause may not be represented in the requirement ledger.",
            ambiguity="missing", blocking=False,
        ))
    candidate_decisions = {(tuple(sorted(item.requirement_ids)), item.ambiguity) for item in candidates}
    generated = [item for item in generated
                 if (tuple(sorted(item.requirement_ids)), item.ambiguity) not in candidate_decisions]
    result: list[ClarificationQuestion] = []
    seen: set[tuple[str, tuple[str, ...]]] = set()
    used_ids: set[str] = set()
    for item in [*candidates, *generated, *additions]:
        if not set(item.requirement_ids) <= by_id.keys():
            continue
        lexical = re.sub(r"\W+", " ", item.question.casefold()).strip()
        key = (lexical, tuple(sorted(item.requirement_ids)))
        if key in seen:
            continue
        seen.add(key)
        if item.id in used_ids:
            item = item.model_copy(update={"id": f"auto-{len(result) + 1}"})
        used_ids.add(item.id)
        result.append(ensure_question_answer_spec(item, requirements))
    return result


async def deduplicate_semantically(questions: list[ClarificationQuestion],
                                   embedder: EmbeddingModel | None,
                                   deadline: float) -> list[ClarificationQuestion]:
    """Collapse paraphrases only when they cite the same decision and share words."""
    if embedder is None or len(questions) < 2:
        return questions
    try:
        vectors = await embedder.embed([item.question for item in questions], deadline)
        if vectors.shape[0] != len(questions):
            return questions
    except Exception:
        return questions
    result: list[ClarificationQuestion] = []
    retained_indices: list[int] = []
    for index, item in enumerate(questions):
        words = set(re.findall(r"[a-z]{4,}", item.question.casefold()))
        duplicate = False
        for previous_index in retained_indices:
            previous = questions[previous_index]
            if (set(item.requirement_ids) != set(previous.requirement_ids) or
                    item.ambiguity != previous.ambiguity):
                continue
            other = set(re.findall(r"[a-z]{4,}", previous.question.casefold()))
            lexical = len(words & other) / len(words | other) if words | other else 0
            semantic = cosine(np.asarray(vectors[index]), np.asarray(vectors[previous_index:previous_index + 1]))[0]
            if lexical >= 0.5 and semantic >= 0.88:
                duplicate = True
                break
        if not duplicate:
            retained_indices.append(index)
            result.append(item)
    return result
