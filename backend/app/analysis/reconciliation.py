"""Selective, verified changes to an atomic requirement ledger."""

from __future__ import annotations

import asyncio
import json
from time import monotonic
from typing import Literal

from pydantic import BaseModel, Field

from app.analysis.hybrid_verification import verify_ledger
from app.analysis.ledger import (AtomicExtraction, AtomicRequirement, ClaimVerification, Modality,
                                 RequirementLedger, VerificationState, build_ledger)
from app.analysis.render import render_brief
from app.analysis.local_workers import run_local
from app.analysis.support import content_tokens
from app.analysis.verification import verify_brief
from app.schemas import ExtractorResult, RequirementCategory, RequirementStatus, RevisionAttempt, VerificationReport


class ReconciliationOperation(BaseModel):
    operation: Literal["update", "add", "remove", "reject", "mark_uncertain"]
    requirement_id: str | None = None
    omission_segment_id: str | None = None
    statement: str | None = Field(default=None, min_length=1)
    category: RequirementCategory | None = None
    status: RequirementStatus | None = None
    modality: Modality | None = None
    polarity: Literal["positive", "negative"] | None = None
    evidence_ids: list[str] | None = None


class ReconciliationBatch(BaseModel):
    operations: list[ReconciliationOperation] = Field(default_factory=list)


def route(ledger: RequirementLedger, report: VerificationReport, *, max_claims: int = 12,
          max_omissions: int = 6) -> dict:
    """Send only strong disputes and actionable coverage gaps to the model."""
    by_id = {item.id: item for item in ledger.requirements}
    targets = [result for result in report.requirement_results
               if result.requirement_id in by_id and result.state in {"contradicted", "unsupported"}]
    strong_ids = {issue.requirement_id for issue in report.issues
                  if issue.requirement_id and issue.kind in {"contradiction", "unsupported_value"}}
    targets.sort(key=lambda result: (result.requirement_id not in strong_ids,
                                     result.state != "contradicted"))
    targets = targets[:max_claims]
    omissions = [item for item in report.coverage_findings if item.state == "potential_omission"][:max_omissions]
    segment_ids = {ref for result in targets for ref in by_id[result.requirement_id].evidence_ids}
    segment_ids.update(item.segment_id for item in omissions)
    segments = [segment for segment in ledger.segments if segment.id in segment_ids]
    accepted = [item for item in ledger.requirements if item.verification.state == VerificationState.SUPPORTED]
    return {
        "disputed": [{"id": by_id[result.requirement_id].id,
                      "statement": by_id[result.requirement_id].statement,
                      "evidence_ids": by_id[result.requirement_id].evidence_ids,
                      "finding": result.explanation,
                      "state": result.state} for result in targets],
        "omissions": [{"segment_id": item.segment_id, "clause": item.source_quote}
                      for item in omissions],
        "evidence": [{"id": segment.id, "text": segment.text} for segment in segments],
        "accepted": [{"id": item.id, "statement": item.statement,
                      "modality": item.modality} for item in accepted[:30]],
    }


def _candidate(ledger: RequirementLedger, operation: ReconciliationOperation,
               authorized_ids: set[str], omission_ids: set[str]) -> RequirementLedger:
    candidate = ledger.model_copy(deep=True)
    target = candidate.get(operation.requirement_id or "")
    if operation.operation == "add":
        if operation.omission_segment_id not in omission_ids or operation.requirement_id:
            raise ValueError("Addition does not target an authorized omission")
        if not all((operation.statement, operation.category, operation.status,
                    operation.modality, operation.polarity, operation.evidence_ids)):
            raise ValueError("Addition is incomplete")
        if operation.omission_segment_id not in operation.evidence_ids:
            raise ValueError("Addition must cite the omitted clause")
        existing = {item.id for item in candidate.requirements}
        number = 1
        while f"R{number:03d}" in existing:
            number += 1
        item = AtomicRequirement(id=f"R{number:03d}", statement=operation.statement,
                                 category=operation.category, status=operation.status,
                                 modality=operation.modality, polarity=operation.polarity,
                                 evidence_ids=operation.evidence_ids)
        candidate.requirements.append(item)
    else:
        if target is None or target.id not in authorized_ids:
            raise ValueError("Operation targets an accepted or unknown requirement")
        if operation.operation in {"remove", "reject"}:
            candidate.requirements = [item for item in candidate.requirements if item.id != target.id]
            candidate.questions = [q for q in candidate.questions if target.id not in q.requirement_ids]
            return candidate
        if operation.operation == "mark_uncertain":
            target.status = RequirementStatus.UNCLEAR
            target.verification = ClaimVerification(state=VerificationState.UNCERTAIN,
                                                    issues=["Reconciliation marked this claim uncertain"])
            return candidate
        if operation.operation != "update" or not operation.statement or not operation.evidence_ids:
            raise ValueError("Update is incomplete")
        for field in ("statement", "category", "status", "modality", "polarity", "evidence_ids"):
            value = getattr(operation, field)
            if value is not None:
                setattr(target, field, value)
        target.verification = ClaimVerification()
        item = target
    normalized = " ".join(item.statement.casefold().split()).rstrip(".")
    if any(other.id != item.id and " ".join(other.statement.casefold().split()).rstrip(".") == normalized
           for other in candidate.requirements):
        raise ValueError("Duplicate requirement")
    words = content_tokens(item.statement)
    for other in candidate.requirements:
        if other.id == item.id:
            continue
        other_words = content_tokens(other.statement)
        overlap = len(words & other_words) / max(1, len(words | other_words))
        if overlap >= 0.8 or (overlap >= 0.5 and item.polarity != other.polarity):
            raise ValueError("Duplicate or conflicting requirement")
    checked, warnings = build_ledger(AtomicExtraction.model_validate({
        "title": candidate.title, "objective": candidate.objective,
        "requirements": [record.model_dump() for record in candidate.requirements],
        "questions": [question.model_dump() for question in candidate.questions],
    }), candidate.segments)
    if warnings or len(checked.requirements) != len(candidate.requirements):
        raise ValueError("Patch has invalid structure or evidence")
    return candidate


async def reconcile(ledger: RequirementLedger, report: VerificationReport,
                    check_results: list[ExtractorResult], *, provider, source,
                    spacy_source, regex_source, project_context: str, settings,
                    embedder, nli, deadline: float):
    request = route(ledger, report, max_claims=settings.analysis_reconciliation_max_claims,
                    max_omissions=settings.analysis_reconciliation_max_omissions)
    if not request["disputed"] and not request["omissions"]:
        report.revision_stop_reason = "not_needed"
        return ledger, report, check_results, []
    if not hasattr(provider, "reconcile") or settings.analysis_max_revisions == 0:
        report.revision_stop_reason = "disabled"
        return ledger, report, check_results, []
    remaining = min(settings.analysis_reconciliation_budget_seconds,
                    deadline - monotonic() - settings.analysis_finalization_reserve_seconds)
    if remaining <= 0:
        report.revision_stop_reason = "deadline"
        return ledger, report, check_results, ["Reconciliation skipped because the analysis deadline is near."]
    before = sum(item.verification.state in {VerificationState.CONTRADICTED, VerificationState.UNSUPPORTED}
                 for item in ledger.requirements)
    attempt = RevisionAttempt(attempt=1, issues_before=before, outcome="provider_error")
    report.revision_attempts = 1
    report.revision_history = [attempt]
    try:
        batch = await asyncio.wait_for(provider.reconcile(request, project_context), remaining)
        batch = ReconciliationBatch.model_validate(batch)
        if len(batch.operations) > 30:
            raise ValueError("Too many reconciliation operations")
    except TimeoutError:
        attempt.outcome = report.revision_stop_reason = "timeout"
        return ledger, report, check_results, ["Reconciliation timed out; verified requirements were preserved."]
    except Exception:
        attempt.outcome = report.revision_stop_reason = "provider_error"
        return ledger, report, check_results, ["Reconciliation was unavailable; verified requirements were preserved."]
    authorized = {item["id"] for item in request["disputed"]}
    omissions = {item["segment_id"] for item in request["omissions"]}
    accepted = {item.id: item.model_dump() for item in ledger.requirements
                if item.verification.state == VerificationState.SUPPORTED}
    warnings = []
    for operation in batch.operations:
        if deadline - monotonic() <= settings.analysis_finalization_reserve_seconds:
            warnings.append("Reconciliation verification stopped at the analysis deadline.")
            break
        try:
            candidate = _candidate(ledger, operation, authorized, omissions)
            baseline, results = await asyncio.wait_for(run_local(
                verify_brief, source, render_brief(candidate), candidate.public_requirements(),
                spacy_source, regex_source, project_context),
                deadline - monotonic() - settings.analysis_finalization_reserve_seconds)
            candidate_report = await asyncio.wait_for(
                verify_ledger(candidate, baseline, settings, embedder, nli),
                deadline - monotonic() - settings.analysis_finalization_reserve_seconds)
            if any(candidate.get(key) is None or candidate.get(key).model_dump() != value
                   for key, value in accepted.items()):
                raise ValueError("Accepted requirement changed")
            old_bad = {item.id for item in ledger.requirements if item.verification.state in
                       {VerificationState.CONTRADICTED, VerificationState.UNSUPPORTED}}
            new_bad = {item.id for item in candidate.requirements if item.verification.state in
                       {VerificationState.CONTRADICTED, VerificationState.UNSUPPORTED}}
            if new_bad - old_bad:
                raise ValueError("Patch introduced an unsupported claim")
            if operation.operation in {"add", "update"}:
                changed = next(item for item in candidate.requirements
                               if item.id == (operation.requirement_id or candidate.requirements[-1].id))
                if changed.verification.state != VerificationState.SUPPORTED:
                    raise ValueError("Patch did not verify as supported")
            if operation.operation == "add" and len(candidate.requirements) <= len(ledger.requirements):
                raise ValueError("Addition was lost")
            if operation.operation == "add" and any(
                finding.segment_id == operation.omission_segment_id and finding.state == "potential_omission"
                for finding in candidate_report.coverage_findings):
                raise ValueError("Addition did not cover the omitted clause")
            if operation.operation == "update" and not (old_bad - new_bad):
                raise ValueError("Update did not resolve the disputed claim")
            if operation.operation == "mark_uncertain" and candidate.get(operation.requirement_id).verification.state in {
                VerificationState.CONTRADICTED, VerificationState.UNSUPPORTED}:
                raise ValueError("Uncertain mark did not resolve the claim")
            ledger, report, check_results = candidate, candidate_report, results
            accepted = {item.id: item.model_dump() for item in ledger.requirements
                        if item.verification.state == VerificationState.SUPPORTED}
            if operation.requirement_id:
                authorized.discard(operation.requirement_id)
            attempt.accepted = True
            attempt.outcome = "improved"
        except Exception as exc:
            warnings.append(f"Reconciliation patch rejected: {type(exc).__name__}.")
    attempt.issues_after = sum(item.verification.state in {VerificationState.CONTRADICTED,
                                                            VerificationState.UNSUPPORTED}
                               for item in ledger.requirements)
    report.revision_attempts = 1
    report.revision_history = [attempt]
    report.revision_stop_reason = "improved" if attempt.accepted else "no_improvement"
    return ledger, report, check_results, warnings
