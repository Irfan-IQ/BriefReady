import asyncio
from time import monotonic
from collections.abc import Callable
from uuid import uuid4

from app.analysis.cache import cache_key, get_cached, set_cached
from app.analysis.feedback import refine_brief
from app.analysis.telemetry import PipelineTelemetry
from app.analysis.gemini_manager import GeminiServiceUnavailable
from app.analysis.gemini_provider import GeminiProvider, MockGeminiProvider
from app.analysis.models import GeminiBrief, NormalizedInput
from app.analysis.ledger import AtomicExtraction, VerificationState, build_ledger
from app.analysis.segments import SourceSegment, segment_source
from app.analysis.render import render_brief
from app.analysis.normalization import normalize_plain_text
from app.analysis.regex_extractor import extract_regex
from app.analysis.spacy_extractor import extract_spacy
from app.analysis.verification import verify_brief
from app.analysis.hybrid_verification import verify_ledger
from app.analysis.reconciliation import reconcile
from app.analysis.clarification_integration import deduplicate_semantically, final_questions
from app.analysis.capabilities import semantic_capabilities
from app.engines.clarifications import rank_clarifications
from app.engines.contracts import ClarificationRankingInput
from app.analysis.local_workers import run_local
from app.analysis.semantic_runtime import get_semantic_models
from app.engines.action_brief import generate_action_brief
from app.engines.contracts import ActionBriefInput, TechnologyRecommendationInput
from app.engines.technology import rank_candidates
from app.config import Settings, get_settings
from app.schemas import ActionTask, AnalysisResponse, ClientInput, ExtractedRequirement, ExtractorResult, SourceEvidence, VerificationReport
from app.titles import derive_chat_title, normalize_generated_title


async def _analyze_atomic(client_input: ClientInput, gemini: GeminiProvider, output: AtomicExtraction,
                          source: NormalizedInput, segments: list[SourceSegment], spacy_source,
                          regex_source, project_context: str, telemetry: PipelineTelemetry,
                          key: str, settings: Settings, embedder, nli, source_task,
                          deadline: float, progress: Callable[[str, dict], None] | None = None,
                          auxiliary_warnings: list[str] | None = None) -> AnalysisResponse:
    ledger, warnings = build_ledger(output, segments)
    initial_requirements = {item.id: item.model_dump(exclude={"verification"}) for item in ledger.requirements}
    warnings.extend(auxiliary_warnings or [])
    if isinstance(gemini, MockGeminiProvider):
        warnings.append("Preview mode: this is a mock response; no LLM generated this brief.")
    telemetry.stop("extract")
    if progress:
        progress("extraction_completed", {"requirement_count": len(ledger.requirements), "provisional": True})
    brief = render_brief(ledger)
    requirements = ledger.public_requirements()
    telemetry.start("verify")
    try:
        verification, check_results = await asyncio.wait_for(run_local(
            verify_brief, source, brief, requirements, spacy_source, regex_source, project_context),
            min(settings.analysis_verification_budget_seconds, max(0.001, deadline - monotonic())))
    except Exception as exc:
        verification = VerificationReport(status="limited", limitations=[f"Grounding checks could not complete ({type(exc).__name__})."])
        check_results = []
    telemetry.stop("verify")
    telemetry.start("semantic")
    source_vectors = None
    source_error = None
    if source_task is not None:
        try:
            source_vectors = await asyncio.wait_for(
                source_task, max(0.001, deadline - monotonic() - settings.analysis_finalization_reserve_seconds))
        except Exception as exc:
            source_error = f"Source embedding unavailable ({type(exc).__name__})"
    try:
        verification = await asyncio.wait_for(verify_ledger(ledger, verification, settings, embedder, nli,
                                             source_vectors=source_vectors, source_error=source_error),
                                             max(0.001, deadline - monotonic() - settings.analysis_finalization_reserve_seconds))
    except Exception as exc:
        verification.status = "limited"
        verification.limitations.append(f"Semantic verification could not complete ({type(exc).__name__}).")
    telemetry.stop("semantic")
    telemetry.set("semantic_stage_ms", verification.stage_timings_ms)
    if progress:
        progress("verification_completed", {"brief_markdown": render_brief(ledger),
                                            "requirements": [item.model_dump(mode="json") for item in ledger.public_requirements()],
                                            "verification": verification.model_dump(mode="json")})
    telemetry.start("reconciliation")
    ledger, verification, check_results, reconciliation_warnings = await reconcile(
        ledger, verification, check_results, provider=gemini, source=source,
        spacy_source=spacy_source, regex_source=regex_source,
        project_context=project_context, settings=settings, embedder=embedder, nli=nli,
        deadline=deadline)
    telemetry.stop("reconciliation")
    if progress:
        progress("reconciliation_completed", {"attempts": verification.revision_attempts,
                                                "accepted": sum(item.accepted for item in verification.revision_history)})
    warnings.extend(reconciliation_warnings)
    brief = render_brief(ledger)
    requirements = ledger.public_requirements()
    ledger.questions = final_questions(requirements, ledger.questions, verification)
    try:
        ledger.questions = await asyncio.wait_for(
            deduplicate_semantically(ledger.questions, embedder, settings.semantic_deadline_seconds),
            max(0.001, min(settings.semantic_deadline_seconds,
                           deadline - monotonic() - settings.analysis_finalization_reserve_seconds)))
    except Exception:
        pass
    if ledger.questions:
        ranked = rank_clarifications(ClarificationRankingInput(questions=ledger.questions, requirements=requirements),
                                     source_text=client_input.text)
        by_question_id = {q.id: q for q in ledger.questions}
        ledger.questions = [by_question_id[item.question_id] for item in ranked.ranked]
    brief = render_brief(ledger)
    if warnings:
        verification.limitations.extend(message for message in warnings if "quarantined" in message)
        if verification.status == "passed":
            verification.status = "limited"
    warnings.extend(verification.limitations)
    if verification.issues:
        warnings.append(f"The draft has {len(verification.issues)} potential grounding issue(s). Review the verification details.")
    omissions = sum(item.state == "potential_omission" for item in verification.coverage_findings)
    if omissions:
        warnings.append(f"{omissions} actionable source clause(s) may be missing from the extracted requirements.")
    try:
        semantic_tasks, semantic_tags = await asyncio.wait_for(
            semantic_capabilities(requirements, embedder, settings.semantic_deadline_seconds),
            max(0.001, min(settings.semantic_deadline_seconds,
                           deadline - monotonic() - settings.analysis_finalization_reserve_seconds)))
    except Exception:
        semantic_tasks, semantic_tags = {}, {}
    telemetry.start("engines")
    draft_ids = {item.id for item in ledger.requirements
                 if item.verification.state not in {"unsupported", "contradicted"}
                 and item.model_dump(exclude={"verification"}) == initial_requirements.get(item.id)}
    question_ids = {question.id for question in ledger.questions}
    candidates = [ActionTask(
        id=step.id, title=step.heading, description=step.instructions, priority=2,
        depends_on=step.depends_on, requirement_ids=step.requirement_ids,
        explanation=f"Completion check: {step.completion_check}",
        blocking_clarification_ids=step.blocking_clarification_ids,
    ) for step in output.action_draft if set(step.requirement_ids) <= draft_ids
        and set(step.blocking_clarification_ids) <= question_ids]
    # A removed prerequisite must never turn a dependent task into a ready task.
    while candidates:
        ids = [task.id for task in candidates]
        valid = [task for task in candidates if ids.count(task.id) == 1 and set(task.depends_on) <= set(ids)]
        if len(valid) == len(candidates):
            break
        candidates = valid
    if len(candidates) < len(output.action_draft):
        warnings.append("Some proposed roadmap steps had invalid references or changed requirements and were omitted.")
    async def action():
        try:
            result = await run_local(generate_action_brief, ActionBriefInput(
                requirements=requirements, questions=ledger.questions, candidate_tasks=candidates,
                semantic_matches=semantic_tasks,
                clarification_question_ids=[q.id for q in ledger.questions if q.blocking]))
            return result.ordered_tasks, ("Action graph needs review: " + "; ".join(result.validation_errors)
                                          if result.validation_errors else None)
        except Exception as exc:
            return [], f"Action brief generation failed: {type(exc).__name__}"

    async def technology():
        if client_input.project_type != "software":
            return [], None
        try:
            result = await run_local(rank_candidates, TechnologyRecommendationInput(
                project_type="software", requirements=requirements, semantic_tags=semantic_tags))
            return result.ranked_candidates, None
        except Exception as exc:
            return [], f"Technology recommendation failed: {type(exc).__name__}"

    try:
        (tasks, action_warning), (stacks, tech_warning) = await asyncio.wait_for(
            asyncio.gather(action(), technology()),
            max(0.001, deadline - monotonic() - settings.analysis_finalization_reserve_seconds))
    except TimeoutError:
        tasks, stacks = [], []
        action_warning = "Secondary outputs exceeded the analysis deadline."
        tech_warning = None
    warnings.extend(message for message in (action_warning, tech_warning) if message)
    action_draft = "\n\n".join(
        f"## {task.title}\n\n{task.description}\n\n{task.explanation}" for task in tasks
    ) if candidates else ""
    telemetry.stop("engines")
    if progress:
        progress("outputs_completed", {"tasks": len(tasks), "stack_candidates": len(stacks)})
    response = AnalysisResponse(
        analysis_id=str(uuid4()), chat_title=normalize_generated_title(ledger.title) or derive_chat_title(client_input.text),
        analysis_status="mock" if isinstance(gemini, MockGeminiProvider) else "degraded" if warnings or verification.status != "passed" else "complete",
        warnings=list(dict.fromkeys(warnings)), input=client_input, requirements=requirements,
        extractor_results=[ExtractorResult(extractor="gemini", requirements=requirements), *check_results],
        questions=ledger.questions, tasks=tasks, stack_candidates=stacks,
        brief_markdown=brief, action_draft_markdown=action_draft, verification=verification)
    telemetry.set("revision_attempts", verification.revision_attempts)
    telemetry.set("reconciliation_accepted_patches", sum(item.accepted for item in verification.revision_history))
    telemetry.set("requirement_states", {state: sum(item.verification.state == state for item in ledger.requirements)
                                         for state in VerificationState})
    telemetry.set("potential_omissions", omissions)
    telemetry.set("final_issue_count", len(verification.issues))
    telemetry.set("analysis_status", response.analysis_status)
    telemetry.stop("total")
    telemetry.emit()
    if response.analysis_status == "complete" and key:
        set_cached(key, response)
    return response


def _requirements(output: GeminiBrief, text: str, source_id: str) -> list[ExtractedRequirement]:
    """Check response integrity and locate quotes, without judging LLM semantics."""
    requirements = []
    ids: set[str] = set()
    for item in output.requirements:
        if item.id in ids or not item.statement.strip():
            raise ValueError("Invalid or duplicate requirement")
        ids.add(item.id)
        evidence = []
        for quote in item.evidence_quotes:
            start = text.find(quote)
            if not quote or start < 0:
                raise ValueError("Requirement evidence is absent from the input")
            evidence.append(SourceEvidence(source_id=source_id, quote=quote, start=start, end=start + len(quote)))
        requirements.append(ExtractedRequirement(
            id=item.id, category=item.category, statement=item.statement,
            status=item.status, confidence=item.confidence, evidence=evidence,
        ))
    question_ids: set[str] = set()
    for question in output.questions:
        if question.id in question_ids or not question.question.strip() or not set(question.requirement_ids) <= ids:
            raise ValueError("Invalid clarification question references")
        question_ids.add(question.id)
    return requirements


def _validate_source_segments(
    segments: list[SourceSegment],
    source_text: str,
    source_id: str,
) -> list[SourceSegment]:
    if not segments:
        raise ValueError("source_segments cannot be empty")
    for seg in segments:
        if seg.source_id != source_id:
            raise ValueError(f"Segment {seg.id} source_id mismatch")
        if seg.start < 0 or seg.end > len(source_text) or seg.end <= seg.start:
            raise ValueError(f"Segment {seg.id} has out-of-bounds offsets")
        if source_text[seg.start:seg.end] != seg.text:
            raise ValueError(f"Segment {seg.id} text does not match canonical source slice")
    return segments


async def _analyze_once(client_input: ClientInput, gemini: GeminiProvider, project_context: str = "", *, settings: Settings | None = None,
                        cache_scope: str = "", progress: Callable[[str, dict], None] | None = None,
                        source_segments: list[SourceSegment] | None = None) -> AnalysisResponse:
    """Extract a requirement ledger, check signals, and compose the public response."""
    source = normalize_plain_text(client_input)
    telemetry = PipelineTelemetry(source_id=source.source_id)
    telemetry.start("total")
    settings = settings or get_settings()
    deadline = monotonic() + settings.analysis_deadline_seconds
    key = _key(client_input, gemini, project_context, settings, cache_scope)
    if cache_scope and source_segments is None and not isinstance(gemini, MockGeminiProvider):
        cached = get_cached(key)
        if cached is not None:
            telemetry.set("cache_hit", True)
            telemetry.stop("total")
            telemetry.emit()
            if progress:
                progress("analysis_completed", {"cached": True})
            return cached
    telemetry.start("extract")
    if progress:
        progress("analysis_started", {"source_id": source.source_id})
    telemetry.start("preprocess")
    segments = (
        _validate_source_segments(source_segments, source.source_text, source.source_id)
        if source_segments is not None
        else segment_source(source.source_text, source.source_id)
    )
    telemetry.stop("preprocess")
    if progress:
        progress("source_processed", {"segment_count": len(segments)})
    embedder, nli = get_semantic_models(settings)
    source_task = (asyncio.create_task(embedder.embed([segment.text for segment in segments[:settings.semantic_max_source_segments]], settings.semantic_deadline_seconds))
                   if embedder is not None and len(segments) > 5 and len(source.source_text) <= settings.semantic_max_input_chars else None)
    numbered = "\n".join(f"[{s.id}] {s.normalized_text}" for s in segments)
    auxiliary = [asyncio.create_task(run_local(function, source.source_text))
                 for function in (extract_spacy, extract_regex)]
    try:
        output = await asyncio.wait_for(
            gemini.extract(numbered, project_context) if project_context else gemini.extract(numbered),
            min(settings.analysis_extraction_budget_seconds,
                max(0.001, deadline - monotonic() - settings.analysis_finalization_reserve_seconds)))
    except TimeoutError as exc:
        for task in auxiliary:
            task.cancel()
        if source_task is not None:
            source_task.cancel()
        telemetry.set("analysis_status", "failed")
        telemetry.set("failure_type", "extraction_deadline")
        telemetry.stop("total")
        telemetry.emit()
        raise GeminiServiceUnavailable("Initial extraction exceeded the analysis deadline; please try again",
                                       "extraction_deadline") from exc
    except Exception as exc:
        for task in auxiliary:
            task.cancel()
        telemetry.set("analysis_status", "failed")
        telemetry.set("failure_type", getattr(exc, "category", type(exc).__name__))
        telemetry.stop("total")
        telemetry.emit()
        if isinstance(exc, GeminiServiceUnavailable):
            raise
        raise GeminiServiceUnavailable("The analysis provider returned an invalid response; please try again.",
                                       "invalid_response") from exc
    auxiliary_budget = max(0, min(1.0, deadline - monotonic() - settings.analysis_finalization_reserve_seconds))
    done, pending = await asyncio.wait(auxiliary, timeout=auxiliary_budget)
    for task in pending:
        task.cancel()
    auxiliary_warnings = []
    auxiliary_results = []
    for name, task in zip(("spaCy", "regex"), auxiliary):
        if task in done and not task.cancelled() and task.exception() is None:
            auxiliary_results.append(task.result())
        else:
            auxiliary_results.append([])
            auxiliary_warnings.append(f"{name} auxiliary extraction was unavailable or exceeded its bounded time.")
    spacy_source, regex_source = auxiliary_results
    if isinstance(output, AtomicExtraction):
        telemetry.set("provider_duration_ms", getattr(gemini, "last_model_duration_ms", None))
        telemetry.set("provider_usage", getattr(gemini, "last_usage", {}))
        telemetry.set("provider_attempts", getattr(gemini, "last_run_stats", {}).get("attempts", 0))
        telemetry.set("credential_failovers", getattr(gemini, "last_run_stats", {}).get("failovers", 0))
        return await _analyze_atomic(client_input, gemini, output, source, segments, spacy_source,
                                     regex_source, project_context, telemetry, key if cache_scope else "",
                                     settings, embedder, nli, source_task, deadline, progress, auxiliary_warnings)
    if source_task is not None:
        source_task.cancel()
    telemetry.set("provider_duration_ms", getattr(gemini, "last_model_duration_ms", None))
    telemetry.set("provider_usage", getattr(gemini, "last_usage", {}))
    telemetry.set("provider_attempts", getattr(gemini, "last_run_stats", {}).get("attempts", 0))
    telemetry.set("credential_failovers", getattr(gemini, "last_run_stats", {}).get("failovers", 0))
    try:
        if isinstance(output, BaseException):
            raise output
        if not isinstance(output, GeminiBrief) or not output.brief_markdown.strip():
            raise ValueError("The LLM did not return a final brief")
        requirements = _requirements(output, source.source_text, source.source_id)
    except GeminiServiceUnavailable as exc:
        telemetry.set("analysis_status", "failed")
        telemetry.set("failure_type", exc.category)
        telemetry.stop("total")
        telemetry.emit()
        raise
    except Exception as exc:
        telemetry.set("analysis_status", "failed")
        telemetry.set("failure_type", type(exc).__name__)
        telemetry.stop("total")
        telemetry.emit()
        # Never manufacture a rule-based brief after a failed model response.
        raise GeminiServiceUnavailable("The analysis provider returned an invalid response; please try again.",
                                       "invalid_response") from exc

    warnings = list(auxiliary_warnings)
    if isinstance(gemini, MockGeminiProvider):
        warnings.append("Preview mode: this is a mock response; no LLM generated this brief.")

    telemetry.stop("extract")
    if progress:
        progress("extraction_completed", {"requirement_count": len(requirements), "provisional": True})
    telemetry.start("verify")
    try:
        verification, check_results = await asyncio.wait_for(run_local(
            verify_brief, source, output.brief_markdown, requirements, spacy_source, regex_source, project_context,
        ), min(settings.analysis_verification_budget_seconds, max(0.001, deadline - monotonic())))
    except Exception as exc:
        verification = VerificationReport(status="limited", limitations=[f"Grounding checks could not complete ({type(exc).__name__})."])
        check_results = []
    telemetry.stop("verify")
    if progress:
        progress("verification_completed", {"verification": verification.model_dump(mode="json")})
    telemetry.start("refine")
    try:
        output, requirements, verification, check_results, revision_warnings = await asyncio.wait_for(refine_brief(
            output, requirements, verification, check_results, provider=gemini, source=source,
            spacy_source=spacy_source, regex_source=regex_source, project_context=project_context,
            settings=settings, validate=_requirements,
        ), max(0.001, deadline - monotonic() - settings.analysis_finalization_reserve_seconds))
    except TimeoutError:
        verification.status = "limited"
        verification.revision_stop_reason = "deadline"
        revision_warnings = ["Legacy revision exceeded the analysis deadline; the checked draft was preserved."]
    warnings.extend(revision_warnings)
    if auxiliary_warnings:
        verification.limitations.extend(auxiliary_warnings)
        if verification.status == "passed":
            verification.status = "limited"
    if verification.issues:
        warnings.append(f"The final LLM draft has {len(verification.issues)} potential grounding issue(s). Review the verification details.")
    warnings.extend(verification.limitations)
    telemetry.stop("refine")
    if progress:
        progress("reconciliation_completed", {"attempts": verification.revision_attempts})

    # Downstream engines are pure, independent functions over the finalised
    # requirements. Parallelise them so the hot path is max(action, tech)
    # rather than their sum.
    telemetry.start("engines")

    async def _run_action_brief():
        try:
            result = await run_local(
                generate_action_brief,
                ActionBriefInput(
                    requirements=requirements,
                    clarification_question_ids=[q.id for q in output.questions if q.blocking],
                ),
            )
            return result.ordered_tasks, None
        except Exception as exc:
            return [], f"Action brief generation failed: {type(exc).__name__}"

    async def _run_tech_rank():
        if client_input.project_type != "software":
            return [], None
        try:
            result = await run_local(
                rank_candidates,
                TechnologyRecommendationInput(project_type="software", requirements=requirements),
            )
            return result.ranked_candidates, None
        except Exception as exc:
            return [], f"Technology recommendation failed: {type(exc).__name__}"

    (tasks, action_warning), (stack_candidates, tech_warning) = await asyncio.gather(
        _run_action_brief(), _run_tech_rank(),
    )
    for warning in (action_warning, tech_warning):
        if warning:
            warnings.append(warning)
    telemetry.stop("engines")
    if progress:
        progress("outputs_completed", {"tasks": len(tasks), "stack_candidates": len(stack_candidates)})

    status = "mock" if isinstance(gemini, MockGeminiProvider) else ("degraded" if warnings else "complete")
    response = AnalysisResponse(
        analysis_id=str(uuid4()), chat_title=normalize_generated_title(output.title) or derive_chat_title(client_input.text),
        analysis_status=status, warnings=warnings,
        input=client_input, requirements=requirements,
        extractor_results=[ExtractorResult(extractor="gemini", requirements=requirements), *check_results],
        questions=output.questions, tasks=tasks, stack_candidates=stack_candidates,
        brief_markdown=output.brief_markdown, verification=verification,
    )
    telemetry.set("revision_attempts", verification.revision_attempts)
    telemetry.set("final_issue_count", len(verification.issues))
    telemetry.set("analysis_status", response.analysis_status)
    telemetry.stop("total")
    telemetry.emit()
    if cache_scope and not isinstance(gemini, MockGeminiProvider) and response.analysis_status == "complete":
        set_cached(key, response)
    return response


_inflight: dict[tuple[asyncio.AbstractEventLoop, str], asyncio.Task[AnalysisResponse]] = {}


def _key(client_input: ClientInput, gemini: GeminiProvider, project_context: str,
         settings: Settings, cache_scope: str) -> str:
    configuration = settings.model_dump(include={
        "analysis_max_revisions", "analysis_revision_flag_threshold", "analysis_deadline_seconds",
        "analysis_extraction_budget_seconds", "analysis_verification_budget_seconds",
        "analysis_reconciliation_budget_seconds", "analysis_reconciliation_max_claims",
        "analysis_reconciliation_max_omissions", "semantic_mode", "semantic_model_root",
        "embedding_model_id", "nli_model_id", "semantic_top_k", "semantic_max_input_chars",
        "semantic_max_coverage_clauses", "semantic_entailment_threshold",
        "semantic_contradiction_threshold"})
    return cache_key(client_input.text, project_context, scope=cache_scope,
                     configuration=f"phase4-clarification-v1|{client_input.source_id}|{client_input.project_type}|"
                                   f"{type(gemini).__name__}|{getattr(gemini, 'model', '')}|{configuration}")


async def analyze(client_input: ClientInput, gemini: GeminiProvider, project_context: str = "", *,
                  settings: Settings | None = None, cache_scope: str = "",
                  progress: Callable[[str, dict], None] | None = None,
                  source_segments: list[SourceSegment] | None = None) -> AnalysisResponse:
    settings = settings or get_settings()
    if not cache_scope or isinstance(gemini, MockGeminiProvider) or progress or source_segments is not None:
        return await _analyze_once(client_input, gemini, project_context, settings=settings,
                                   cache_scope=cache_scope, progress=progress,
                                   source_segments=source_segments)
    key = (asyncio.get_running_loop(), _key(client_input, gemini, project_context, settings, cache_scope))
    task = _inflight.get(key)
    if task is None:
        task = asyncio.create_task(_analyze_once(client_input, gemini, project_context,
                                                 settings=settings, cache_scope=cache_scope))
        _inflight[key] = task
        def cleanup(completed: asyncio.Task[AnalysisResponse]) -> None:
            if _inflight.get(key) is completed:
                _inflight.pop(key, None)
            if not completed.cancelled():
                completed.exception()  # consume failures when every waiter disconnected
        task.add_done_callback(cleanup)
        return await asyncio.shield(task)
    result = await asyncio.shield(task)
    return result.model_copy(deep=True, update={"analysis_id": str(uuid4())})
