"""Bounded generate/verify/revise loop; the displayed prose always comes from the LLM."""

import asyncio
from collections.abc import Callable
from time import monotonic

from app.analysis.gemini_provider import GeminiProvider
from app.analysis.local_workers import run_local
from app.analysis.models import Finding, GeminiBrief, NormalizedInput, SpacyOutput
from app.analysis.verification import verify_brief
from app.config import Settings
from app.schemas import ExtractedRequirement, ExtractorResult, RevisionAttempt, VerificationReport


_ISSUE_WEIGHTS = {
    "contradiction": 1.0,
    "unsupported_value": 1.0,
    "unsupported_entity": 0.4,
    "unverified_capability": 0.3,
}


def issue_score(report: VerificationReport) -> tuple[int, float]:
    """Return (strong_issue_count, weighted_total).

    Weighted total lets the refine loop stop chasing paraphrase noise: a
    revision that trades a strong issue for an unverified_capability is still
    an improvement, while a revision that swaps two light issues for one
    weakly-weighted new one is not.
    """
    issues = {(item.checker, item.kind, " ".join(item.generated_quote.casefold().split()).rstrip(" ."))
              for item in report.issues}
    strong = sum(kind in {"contradiction", "unsupported_value"} for _, kind, _ in issues)
    weighted = sum(_ISSUE_WEIGHTS.get(kind, 0.5) for _, kind, _ in issues)
    return strong, round(weighted, 4)


async def refine_brief(output: GeminiBrief, requirements: list[ExtractedRequirement],
                       report: VerificationReport, check_results: list[ExtractorResult], *, provider: GeminiProvider,
                       source: NormalizedInput, spacy_source: SpacyOutput | BaseException,
                       regex_source: list[Finding] | BaseException, project_context: str,
                       settings: Settings, validate: Callable[[GeminiBrief, str, str], list[ExtractedRequirement]],
                       ) -> tuple[GeminiBrief, list[ExtractedRequirement], VerificationReport, list[ExtractorResult], list[str]]:
    initial_count = issue_score(report)[1]
    history = []
    warnings = []
    seen = {output.model_dump_json()}
    deadline = monotonic() + settings.analysis_revision_timeout_seconds
    stop_reason = "not_needed"
    while True:
        strong, count = issue_score(report)
        if count == 0:
            stop_reason = "resolved" if history else "not_needed"
            break
        if strong == 0 and count < settings.analysis_revision_flag_threshold:
            stop_reason = "below_threshold"
            break
        if len(history) >= settings.analysis_max_revisions:
            stop_reason = "max_revisions" if settings.analysis_max_revisions else "disabled"
            break
        attempt = RevisionAttempt(attempt=len(history) + 1, issues_before=count, outcome="provider_error")
        history.append(attempt)
        remaining = deadline - monotonic()
        if remaining <= 0:
            attempt.outcome = stop_reason = "timeout"
            break
        try:
            async with asyncio.timeout(remaining):
                candidate = await provider.revise(source.markdown, output.model_copy(deep=True), report.model_copy(deep=True), project_context)
        except TimeoutError:
            attempt.outcome = stop_reason = "timeout"
            warnings.append("Automatic revision timed out; the best checked LLM draft is retained.")
            break
        except Exception:
            stop_reason = "provider_error"
            warnings.append("Automatic revision was unavailable; the best checked LLM draft is retained.")
            break
        try:
            if not isinstance(candidate, GeminiBrief) or not candidate.brief_markdown.strip():
                raise ValueError("Empty or invalid revision")
            candidate_requirements = validate(candidate, source.source_text, source.source_id)
        except Exception:
            attempt.outcome = stop_reason = "invalid_response"
            warnings.append("The revision response was invalid; the best checked LLM draft is retained.")
            break
        fingerprint = candidate.model_dump_json()
        if fingerprint in seen:
            attempt.issues_after = count
            attempt.outcome = stop_reason = "repeated_response"
            break
        seen.add(fingerprint)
        try:
            async with asyncio.timeout(max(0, deadline - monotonic())):
                candidate_report, candidate_results = await run_local(
                    verify_brief, source, candidate.brief_markdown, candidate_requirements,
                    spacy_source, regex_source, project_context,
                )
            if candidate_report.status == "not_run" or set(candidate_report.limitations) - set(report.limitations):
                raise ValueError("Revision verification lost coverage")
        except TimeoutError:
            attempt.outcome = stop_reason = "timeout"
            warnings.append("Revision verification timed out; the best checked LLM draft is retained.")
            break
        except Exception:
            attempt.outcome = stop_reason = "verification_unavailable"
            warnings.append("The revision could not be fully checked; the best checked LLM draft is retained.")
            break
        candidate_score = issue_score(candidate_report)
        attempt.issues_after = candidate_score[1]
        if candidate_score[0] > strong or candidate_score[1] > count or candidate_score == (strong, count):
            attempt.outcome = stop_reason = "no_improvement"
            break
        attempt.accepted = True
        attempt.outcome = "improved"
        output, requirements, report, check_results = candidate, candidate_requirements, candidate_report, candidate_results

    report = report.model_copy(update={
        "initial_issue_count": initial_count, "revision_attempts": len(history),
        "revision_history": history, "revision_stop_reason": stop_reason,
    })
    return output, requirements, report, check_results, warnings
