"""Requirement-level deterministic, retrieval, NLI, and reverse coverage checks."""

from __future__ import annotations

import asyncio
import math
import re
from time import perf_counter

import numpy as np

from app.analysis.ledger import Modality, RequirementLedger, VerificationState
from app.analysis.segments import SourceSegment
from app.analysis.regex_extractor import extract_regex
from app.analysis.semantic_models import EmbeddingModel, NLIModel, SemanticUnavailable, cosine
from app.analysis.support import content_tokens
from app.analysis.verification import _fact_key
from app.config import Settings
from app.schemas import CoverageFinding, RequirementVerificationResult, VerificationReport


_NEGATION = re.compile(r"\b(?:no(?![-\w])|not|never|without|exclude\w*|don't|cannot|can't)\b", re.I)
_UNDECIDED = re.compile(r"\b(?:undecided|not decided|not selected|haven't (?:decided|selected)|not sure)\b", re.I)
_PREFERENCE = re.compile(r"\b(?:prefer|preferred|ideally|would like)\b", re.I)
_CONDITIONAL = re.compile(r"\b(?:if|provided that|depending on|subject to)\b", re.I)
_ACTION = re.compile(r"\b(?:need|want|must|should|can|could|allow|include|exclude|build|create|make|provide|support|browse|view|check|place|order|add|update|launch|deliver|require|use|integrate|show|display|remove|prohibit|prefer)\b", re.I)
_UPPER_BOUND = re.compile(r"\b(?:maximum|max|at most|no more than|not exceed|under|below|up to)\b|<=", re.I)
_LOWER_BOUND = re.compile(r"\b(?:minimum|min|at least|no less than|over|above)\b|>=", re.I)
_GENERIC_FACT = {"budget", "cost", "price", "deadline", "launch", "delivery", "project", "maximum",
                 "minimum", "amount", "total", "within", "day", "week", "hour", "time"}


def _associated_clauses(source: str, claim: str) -> list[str]:
    """Locate the capability named by a claim before applying modal markers.

    Coordinated actions can share a subject, but a marker on a neighbouring
    action must not be promoted to a sentence-wide fact. Ambiguous matches
    stay with semantic verification.
    """
    source = re.sub(r"\bif\b[^,;]+,\s*", lambda match: match.group().replace(",", " "), source, flags=re.I)
    clauses = [part.strip() for part in re.split(
        r"\s*(?:;|,(?!\d)|\bbut\b|\bwhile\b|\bwhereas\b|\band\b)\s*", source, flags=re.I
    ) if part.strip()]
    claim_words = content_tokens(claim) - {"customer", "user", "staff", "website", "site", "product"}
    if not claim_words:
        return []
    overlaps = [(len(claim_words & content_tokens(part)), part) for part in clauses]
    best = max((score for score, _ in overlaps), default=0)
    return [part for score, part in overlaps if score == best] if best else []


def _fact_context(text: str, offset: int) -> set[str]:
    boundaries = [0, *[match.end() for match in re.finditer(r";|,(?!\d)|\band\b", text, re.I)], len(text)]
    start = max(value for value in boundaries if value <= offset)
    end = min(value for value in boundaries if value > offset)
    return content_tokens(text[start:end]) - _GENERIC_FACT


def _score_row(row: dict[str, float]) -> dict[str, float]:
    if set(row) != {"entailment", "contradiction", "neutral"} or any(
        not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or value > 1
        for value in row.values()
    ) or not 0.98 <= sum(row.values()) <= 1.02:
        raise SemanticUnavailable("NLI returned invalid label scores")
    return row


def _exact_findings(item, evidence_text: str) -> list[tuple[str, str]]:
    """Conservative hard facts. Every comparison stays within cited evidence."""
    findings = []
    source_findings = extract_regex(evidence_text)
    claim_findings = extract_regex(item.statement)
    source_facts = [_fact_key(finding) for finding in source_findings]
    claim_facts = [_fact_key(finding) for finding in claim_findings]
    for finding, fact in zip(claim_findings, claim_facts, strict=True):
        if fact is None:
            continue
        same_type = [source for source in source_facts if source and source[0] == fact[0]]
        if same_type and fact not in same_type:
            findings.append(("contradicted", f"{fact[0]} differs from cited evidence"))
        elif not same_type:
            findings.append(("unsupported", f"{fact[0]} is absent from cited evidence"))
        elif len(same_type) > 1:
            claim_context = _fact_context(item.statement, finding.start or 0)
            matches = [source for source in source_findings if _fact_key(source) == fact]
            if claim_context and matches and not any(
                claim_context & _fact_context(evidence_text, source.start or 0) for source in matches
            ):
                findings.append(("unsupported", "Factual value is attached to a different source subject"))
    if claim_facts and source_facts and ((_UPPER_BOUND.search(evidence_text) and _LOWER_BOUND.search(item.statement)) or
                                         (_LOWER_BOUND.search(evidence_text) and _UPPER_BOUND.search(item.statement))):
        findings.append(("contradicted", "Numerical comparison direction differs from cited evidence"))
    associated = _associated_clauses(evidence_text, item.statement)
    source_negative = any(_NEGATION.search(part) for part in associated)
    source_positive = bool(associated) and not source_negative
    capability = item.category in {"feature", "deliverable", "responsibility"}
    if capability and source_negative and item.polarity == "positive" and item.modality != Modality.UNDECIDED:
        findings.append(("contradicted", "Cited evidence excludes the claimed capability"))
    if capability and source_positive and item.polarity == "negative" and not any(_UNDECIDED.search(part) for part in associated):
        findings.append(("contradicted", "Claim excludes a capability not excluded by cited evidence"))
    if any(_PREFERENCE.search(part) for part in associated) and item.modality == Modality.REQUIRED:
        findings.append(("contradicted", "A preference was promoted to a mandatory requirement"))
    if any(_CONDITIONAL.search(part) for part in associated) and item.modality == Modality.REQUIRED:
        findings.append(("contradicted", "A conditional request was promoted to an unconditional requirement"))
    if any(_UNDECIDED.search(part) for part in associated) and item.status == "confirmed" and item.modality != Modality.UNDECIDED:
        findings.append(("unsupported", "An unresolved decision was presented as confirmed"))
    return findings


def _coverage_units(segments: list[SourceSegment]) -> list[tuple[SourceSegment, str]]:
    units = []
    for segment in segments:
        clean = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", segment.text).strip()
        for part in re.split(r",(?!\d)\s*|\s+and\s+", clean, flags=re.I):
            part = part.strip(" .;:")
            if not part:
                continue
            if _ACTION.search(part) or _NEGATION.search(part) or _UNDECIDED.search(part) or extract_regex(part):
                units.append((segment, part))
    return units


def _direct_match(item, cited: list[SourceSegment]) -> bool:
    """Accept only a verbatim, single-segment requirement without semantic inference."""
    if len(cited) != 1:
        return False
    normalize = lambda value: re.sub(r"\s+", " ", value.casefold().strip(" .;:!?"))
    source = cited[0].text
    if normalize(source) != normalize(item.statement):
        return False
    negative = bool(_NEGATION.search(source))
    if negative != (item.polarity == "negative"):
        return False
    if item.modality == Modality.PROHIBITED and not negative:
        return False
    if bool(_CONDITIONAL.search(source)) != (item.modality == Modality.CONDITIONAL):
        return False
    if bool(_PREFERENCE.search(source)) != (item.modality == Modality.PREFERRED):
        return False
    if _UNDECIDED.search(source) and item.modality != Modality.UNDECIDED:
        return False
    return not _exact_findings(item, source)


def _preserves_clause(clause: str, item) -> bool:
    """Reject directional entailment that drops an explicit source qualifier."""
    source_words = content_tokens(clause)
    claim_words = content_tokens(item.statement)
    if source_words - claim_words:
        return False
    if bool(_NEGATION.search(clause)) != (item.polarity == "negative"):
        return False
    if _CONDITIONAL.search(clause) and item.modality != Modality.CONDITIONAL:
        return False
    if _PREFERENCE.search(clause) and item.modality != Modality.PREFERRED:
        return False
    if _UNDECIDED.search(clause) and item.modality != Modality.UNDECIDED:
        return False
    return not any(kind == "contradicted" for kind, _ in _exact_findings(item, clause))


async def verify_ledger(ledger: RequirementLedger, baseline: VerificationReport,
                        settings: Settings, embedder: EmbeddingModel | None,
                        nli: NLIModel | None, *, source_vectors: np.ndarray | None = None,
                        source_error: str | None = None) -> VerificationReport:
    started = perf_counter()
    retrieval_started = perf_counter()
    report = baseline.model_copy(deep=True)
    records = ledger.requirements[:settings.semantic_max_requirements]
    segments = ledger.segments[:settings.semantic_max_source_segments]
    counts: dict[str, int] = {}
    for segment in segments:
        counts[segment.id] = counts.get(segment.id, 0) + 1
    segment_index = {f"{segment.source_id}:{segment.id}": index for index, segment in enumerate(segments)}
    segment_index.update({segment.id: index for index, segment in enumerate(segments) if counts[segment.id] == 1})
    if len(records) < len(ledger.requirements) or len(segments) < len(ledger.segments):
        report.limitations.append("Semantic input limit reached; some records were not checked.")
    too_long = sum(len(segment.text) for segment in ledger.segments) > settings.semantic_max_input_chars
    available = embedder is not None and nli is not None and source_error is None and not too_long
    model_error = source_error or ("Semantic input length limit reached" if too_long else None)
    vectors = source_vectors
    if available and len(segments) > 5 and vectors is None:
        try:
            vectors = await embedder.embed([segment.text for segment in segments], settings.semantic_deadline_seconds)
        except Exception as exc:
            model_error = f"Embedding unavailable ({type(exc).__name__})"
            available = False
    candidates: dict[str, list[int]] = {}
    if available:
        try:
            queries = [item.statement for item in records if item.status != "missing" or item.gap_origin == "explicit"]
            query_vectors = (await embedder.embed(queries, settings.semantic_deadline_seconds)
                             if len(segments) > 5 and queries else None)
            cursor = 0
            for item in records:
                if item.status == "missing" and item.gap_origin != "explicit":
                    candidates[item.id] = []
                    continue
                cited = [segment_index[ref] for ref in item.evidence_ids if ref in segment_index]
                selected = list(cited)
                if len(segments) <= 5:
                    selected.extend(range(len(segments)))
                elif query_vectors is not None and vectors is not None:
                    similarities = cosine(query_vectors[cursor], vectors)
                    selected.extend(np.argsort(-similarities)[:settings.semantic_top_k].tolist())
                cursor += 1
                for index in list(selected):
                    if index - 1 >= 0 and index in cited:
                        selected.append(index - 1)
                    if index + 1 < len(segments) and index in cited:
                        selected.append(index + 1)
                candidates[item.id] = list(dict.fromkeys(selected))[:settings.semantic_top_k + len(cited) + 2]
        except Exception as exc:
            model_error = f"Retrieval unavailable ({type(exc).__name__})"
            available = False
    # One batched model call; repeated premise-hypothesis pairs are deduplicated.
    pairs = []
    for item in records:
        if (item.status == "missing" and item.gap_origin != "explicit") or not available:
            continue
        for index in candidates.get(item.id, []):
            pairs.append((segments[index].text, item.statement))
        cited_text = " ".join(segments[segment_index[ref]].text for ref in item.evidence_ids if ref in segment_index)
        if len(item.evidence_ids) > 1 and cited_text:
            pairs.append((cited_text, item.statement))
    all_units = _coverage_units(segments)
    units = all_units[:settings.semantic_max_coverage_clauses]
    if len(units) < len(all_units):
        report.limitations.append("Coverage clause limit reached; some source clauses were not checked.")
    # Short sources evaluate each actionable clause against each requirement;
    # larger requirement sets use embedding retrieval to bound NLI work.
    coverage_items = [item for item in records if item.status != "missing"]
    coverage_vectors = None
    unit_vectors = None
    if available and len(coverage_items) > 10 and units:
        try:
            coverage_vectors = await embedder.embed([item.statement for item in coverage_items],
                                                    settings.semantic_deadline_seconds)
            unit_vectors = await embedder.embed([clause for _, clause in units],
                                                settings.semantic_deadline_seconds)
        except Exception as exc:
            model_error = f"Coverage retrieval unavailable ({type(exc).__name__})"
            available = False
    coverage_pairs = []
    for unit_index, (_, clause) in enumerate(units):
        if available and coverage_vectors is not None and unit_vectors is not None:
            similarities = cosine(unit_vectors[unit_index], coverage_vectors)
            relevant = [coverage_items[index] for index in np.argsort(-similarities)[:settings.semantic_top_k + 2]]
        else:
            relevant = [item for item in coverage_items if len(records) <= 10 or
                        bool(content_tokens(clause) & content_tokens(item.statement))]
        coverage_pairs.append([(clause, item.statement) for item in relevant[:settings.semantic_top_k + 2]])
        if available:
            pairs.extend(coverage_pairs[-1])
            pairs.extend((item.statement, clause) for item in relevant[:settings.semantic_top_k + 2])
    unique_pairs = list(dict.fromkeys(pairs))
    report.stage_timings_ms["retrieval"] = round((perf_counter() - retrieval_started) * 1000, 2)
    nli_started = perf_counter()
    scores: dict[tuple[str, str], dict[str, float]] = {}
    if available and unique_pairs:
        try:
            predictions = await nli.predict(unique_pairs, settings.semantic_deadline_seconds)
            if len(predictions) != len(unique_pairs):
                raise SemanticUnavailable("NLI returned the wrong number of results")
            scores = {pair: _score_row(row) for pair, row in zip(unique_pairs, predictions, strict=True)}
        except Exception as exc:
            model_error = f"NLI unavailable ({type(exc).__name__})"
            available = False
    report.semantic_available = available
    if not available:
        report.limitations.append(model_error or "Local semantic models are unavailable")
        if report.status == "passed":
            report.status = "limited"
    report.stage_timings_ms["nli"] = round((perf_counter() - nli_started) * 1000, 2)
    decision_started = perf_counter()
    strong_by_id = {}
    for issue in report.issues:
        if issue.requirement_id and issue.kind in {"contradiction", "unsupported_value"}:
            strong_by_id.setdefault(issue.requirement_id, []).append(issue)
    for item in records:
        if item.status == "missing" and item.gap_origin != "explicit":
            state, explanation, method = VerificationState.NOT_APPLICABLE, "Inferred clarification topic, not a client claim", "classification"
            exact = []
            rows = []
        elif any(ref not in segment_index for ref in item.evidence_ids):
            state, explanation, method = VerificationState.UNCERTAIN, "Cited evidence exceeds the semantic input limit", "input_limit"
            exact = []
            rows = []
        else:
            cited_text = " ".join(segments[segment_index[ref]].text for ref in item.evidence_ids)
            exact = _exact_findings(item, cited_text)
            rows = [scores[(segments[index].text, item.statement)] for index in candidates.get(item.id, [])
                    if (segments[index].text, item.statement) in scores]
            joined = (cited_text, item.statement)
            if joined in scores and len(item.evidence_ids) > 1:
                rows.append(scores[joined])
            has_contradiction = any(row["contradiction"] >= settings.semantic_contradiction_threshold for row in rows)
            has_entailment = any(row["entailment"] >= settings.semantic_entailment_threshold for row in rows)
            cited_pairs = [(segments[segment_index[ref]].text, item.statement) for ref in item.evidence_ids]
            if len(item.evidence_ids) > 1:
                cited_pairs.append(joined)
            cited_entailment = any(scores.get(pair, {}).get("entailment", 0) >=
                                   settings.semantic_entailment_threshold for pair in cited_pairs)
            if strong_by_id.get(item.id) or any(kind == "contradicted" for kind, _ in exact):
                state, explanation, method = VerificationState.CONTRADICTED, "Deterministic constraint or polarity conflict", "deterministic"
            elif any(kind == "unsupported" for kind, _ in exact):
                state, explanation, method = VerificationState.UNSUPPORTED, "Factual value or decision absent from cited evidence", "deterministic"
            elif not available:
                cited_segments = [segments[segment_index[ref]] for ref in item.evidence_ids]
                if _direct_match(item, cited_segments):
                    state, explanation, method = VerificationState.SUPPORTED, "Cited evidence directly repeats the claim", "direct_match"
                else:
                    state, explanation, method = VerificationState.UNCERTAIN, "Semantic verification unavailable", "deterministic_only"
            elif has_contradiction and has_entailment:
                state, explanation, method = VerificationState.UNCERTAIN, "Relevant source statements conflict", "nli"
            elif has_contradiction:
                state, explanation, method = VerificationState.CONTRADICTED, "Relevant evidence contradicts the claim", "nli"
            elif has_entailment:
                if cited_entailment:
                    state, explanation, method = VerificationState.SUPPORTED, "Cited evidence entails the claim", "nli"
                else:
                    state, explanation, method = VerificationState.UNCERTAIN, "Retrieved support is not in the displayed evidence", "nli"
            elif rows and all(row["neutral"] >= settings.semantic_entailment_threshold for row in rows):
                state, explanation, method = VerificationState.UNSUPPORTED, "Relevant evidence does not establish the claim", "nli"
            else:
                state, explanation, method = VerificationState.UNCERTAIN, "Semantic relationship is inconclusive", "nli"
        item.verification.state = state
        item.verification.method = method
        item.verification.issues = ([message for _, message in exact] if item.status != "missing" else [])
        if state in {VerificationState.CONTRADICTED, VerificationState.UNSUPPORTED, VerificationState.UNCERTAIN}:
            item.verification.issues.append(explanation)
        related = candidates.get(item.id, [])
        cited = set(item.evidence_ids)
        relationship = ("unavailable" if not available else "conflict" if rows and
                        any(row["contradiction"] >= settings.semantic_contradiction_threshold for row in rows) and
                        any(row["entailment"] >= settings.semantic_entailment_threshold for row in rows) else
                        max(("entailment", "contradiction", "neutral"), key=lambda label: max((row[label] for row in rows), default=0))
                        if rows else None)
        nli_scores = ({label: max(row[label] for row in rows) for label in ("entailment", "contradiction", "neutral")}
                      if rows else {})
        report.requirement_results.append(RequirementVerificationResult(
            requirement_id=item.id, state=state, cited_evidence_ids=item.evidence_ids,
            retrieved_evidence_ids=[segments[index].id for index in related if segments[index].id not in cited],
            deterministic_findings=[message for _, message in exact], semantic_relationship=relationship,
            nli_scores=nli_scores, method=method,
            severity="error" if state == VerificationState.CONTRADICTED else
                     "warning" if state in {VerificationState.UNSUPPORTED, VerificationState.UNCERTAIN} else "none",
            explanation=explanation))
    for (segment, clause), candidate_pairs in zip(units, coverage_pairs, strict=True):
        matching = [item.id for item in coverage_items if _preserves_clause(clause, item) and
                    (re.sub(r"\W+", "", clause.casefold()) == re.sub(r"\W+", "", item.statement.casefold()) or
                     scores.get((item.statement, clause), {}).get("entailment", 0) >=
                     settings.semantic_entailment_threshold)]
        if matching:
            state, explanation = "covered", "A requirement preserves this source clause"
        elif available and candidate_pairs:
            state, explanation = "potential_omission", "No extracted requirement was shown to preserve this actionable clause"
        else:
            state, explanation = "uncertain", "Coverage could not be established"
        report.coverage_findings.append(CoverageFinding(source_id=segment.source_id, segment_id=segment.id,
                                                        source_quote=clause, state=state,
                                                        matched_requirement_ids=matching, explanation=explanation))
    if any(item.state in {VerificationState.CONTRADICTED, VerificationState.UNSUPPORTED} for item in report.requirement_results) or any(
        finding.state == "potential_omission" for finding in report.coverage_findings
    ):
        report.status = "needs_review"
    elif not available and report.status == "passed":
        report.status = "limited"
    report.processing_ms = round((perf_counter() - started) * 1000, 2)
    report.stage_timings_ms["decision_and_coverage"] = round((perf_counter() - decision_started) * 1000, 2)
    return report
