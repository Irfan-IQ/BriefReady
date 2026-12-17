import asyncio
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
from app.analysis.semantic_runtime import get_semantic_models
from app.engines.action_brief import generate_action_brief
from app.engines.contracts import ActionBriefInput, TechnologyRecommendationInput
from app.engines.technology import rank_candidates
from app.config import Settings, get_settings
from app.schemas import AnalysisResponse, ClientInput, ExtractedRequirement, ExtractorResult, SourceEvidence, VerificationReport
from app.titles import derive_chat_title, normalize_generated_title


async def _analyze_atomic(client_input: ClientInput, gemini: GeminiProvider, output: AtomicExtraction,
                          source: NormalizedInput, segments: list[SourceSegment], spacy_source,
                          regex_source, project_context: str, telemetry: PipelineTelemetry,
                          key: str, settings: Settings, embedder, nli, source_task) -> AnalysisResponse:
    ledger, warnings = build_ledger(output, segments)
    if isinstance(gemini, MockGeminiProvider):
        warnings.append("Preview mode: this is a mock response; no LLM generated this brief.")
    telemetry.stop("extract")
    brief = render_brief(ledger)
    requirements = ledger.public_requirements()
    telemetry.start("verify")
    try:
        verification, check_results = await asyncio.to_thread(
            verify_brief, source, brief, requirements, spacy_source, regex_source, project_context)
    except Exception as exc:
        verification = VerificationReport(status="limited", limitations=[f"Grounding checks could not complete ({type(exc).__name__})."])
        check_results = []
    telemetry.stop("verify")
    telemetry.start("semantic")
    source_vectors = None
    source_error = None
    if source_task is not None:
        try:
            source_vectors = await source_task
        except Exception as exc:
            source_error = f"Source embedding unavailable ({type(exc).__name__})"
    verification = await verify_ledger(ledger, verification, settings, embedder, nli,
                                       source_vectors=source_vectors, source_error=source_error)
    telemetry.stop("semantic")
    brief = render_brief(ledger)
    requirements = ledger.public_requirements()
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
    telemetry.start("engines")
    async def action():
        try:
            result = await asyncio.to_thread(generate_action_brief, ActionBriefInput(
                requirements=requirements, clarification_question_ids=[q.id for q in ledger.questions if q.blocking]))
            return result.ordered_tasks, None
        except Exception as exc:
            return [], f"Action brief generation failed: {type(exc).__name__}"

    async def technology():
        if client_input.project_type != "software":
            return [], None
        try:
            result = await asyncio.to_thread(rank_candidates, TechnologyRecommendationInput(
                project_type="software", requirements=requirements))
            return result.ranked_candidates, None
        except Exception as exc:
            return [], f"Technology recommendation failed: {type(exc).__name__}"

    (tasks, action_warning), (stacks, tech_warning) = await asyncio.gather(action(), technology())
    warnings.extend(message for message in (action_warning, tech_warning) if message)
    telemetry.stop("engines")
    response = AnalysisResponse(
        analysis_id=str(uuid4()), chat_title=normalize_generated_title(ledger.title) or derive_chat_title(client_input.text),
        analysis_status="mock" if isinstance(gemini, MockGeminiProvider) else "degraded" if warnings or verification.status != "passed" else "complete",
        warnings=list(dict.fromkeys(warnings)), input=client_input, requirements=requirements,
        extractor_results=[ExtractorResult(extractor="gemini", requirements=requirements), *check_results],
        questions=ledger.questions, tasks=tasks, stack_candidates=stacks,
        brief_markdown=brief, verification=verification)
    telemetry.set("revision_attempts", 0)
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


async def analyze(client_input: ClientInput, gemini: GeminiProvider, project_context: str = "", *, settings: Settings | None = None,
                  cache_scope: str = "") -> AnalysisResponse:
    """Extract a requirement ledger, check signals, and compose the public response."""
    source = normalize_plain_text(client_input)
    telemetry = PipelineTelemetry(source_id=source.source_id)
    telemetry.start("total")
    settings = settings or get_settings()
    key = cache_key(source.source_text, project_context, scope=cache_scope,
                    configuration=f"{client_input.source_id}|{client_input.project_type}|{type(gemini).__name__}|{getattr(gemini, 'model', '')}|{settings.analysis_max_revisions}|{settings.semantic_mode}|{settings.semantic_model_root}|{settings.embedding_model_id}|{settings.nli_model_id}|{settings.semantic_top_k}|{settings.semantic_max_input_chars}|{settings.semantic_max_coverage_clauses}|{settings.semantic_entailment_threshold}|{settings.semantic_contradiction_threshold}")
    if cache_scope and not isinstance(gemini, MockGeminiProvider):
        cached = get_cached(key)
        if cached is not None:
            telemetry.set("cache_hit", True)
            telemetry.stop("total")
            telemetry.emit()
            return cached
    telemetry.start("extract")
    segments = segment_source(source.source_text, source.source_id)
    embedder, nli = get_semantic_models(settings)
    source_task = (asyncio.create_task(embedder.embed([segment.text for segment in segments[:settings.semantic_max_source_segments]], settings.semantic_deadline_seconds))
                   if embedder is not None and len(segments) > 5 and len(source.source_text) <= settings.semantic_max_input_chars else None)
    numbered = "\n".join(f"[{s.id}] {s.normalized_text}" for s in segments)
    output, spacy_source, regex_source = await asyncio.gather(
        gemini.extract(numbered, project_context) if project_context else gemini.extract(numbered),
        asyncio.to_thread(extract_spacy, source.source_text),
        asyncio.to_thread(extract_regex, source.source_text),
        return_exceptions=True,
    )
    if isinstance(output, AtomicExtraction):
        return await _analyze_atomic(client_input, gemini, output, source, segments, spacy_source,
                                     regex_source, project_context, telemetry, key if cache_scope else "",
                                     settings, embedder, nli, source_task)
    if source_task is not None:
        source_task.cancel()
    try:
        if isinstance(output, BaseException):
            raise output
        if not isinstance(output, GeminiBrief) or not output.brief_markdown.strip():
            raise ValueError("The LLM did not return a final brief")
        requirements = _requirements(output, source.source_text, source.source_id)
    except GeminiServiceUnavailable:
        telemetry.set("analysis_status", "failed")
        telemetry.stop("total")
        telemetry.emit()
        raise
    except Exception as exc:
        telemetry.set("analysis_status", "failed")
        telemetry.set("failure_type", type(exc).__name__)
        telemetry.stop("total")
        telemetry.emit()
        # Never manufacture a rule-based brief after a failed model response.
        raise GeminiServiceUnavailable("The LLM could not generate a valid brief; please try again.") from exc

    warnings = []
    if isinstance(gemini, MockGeminiProvider):
        warnings.append("Preview mode: this is a mock response; no LLM generated this brief.")

    telemetry.stop("extract")
    telemetry.start("verify")
    try:
        verification, check_results = await asyncio.to_thread(
            verify_brief, source, output.brief_markdown, requirements, spacy_source, regex_source, project_context,
        )
    except Exception as exc:
        verification = VerificationReport(status="limited", limitations=[f"Grounding checks could not complete ({type(exc).__name__})."])
        check_results = []
    telemetry.stop("verify")
    telemetry.start("refine")
    output, requirements, verification, check_results, revision_warnings = await refine_brief(
        output, requirements, verification, check_results, provider=gemini, source=source,
        spacy_source=spacy_source, regex_source=regex_source, project_context=project_context,
        settings=settings, validate=_requirements,
    )
    warnings.extend(revision_warnings)
    if verification.issues:
        warnings.append(f"The final LLM draft has {len(verification.issues)} potential grounding issue(s). Review the verification details.")
    warnings.extend(verification.limitations)
    telemetry.stop("refine")

    # Downstream engines are pure, independent functions over the finalised
    # requirements. Parallelise them so the hot path is max(action, tech)
    # rather than their sum.
    telemetry.start("engines")

    async def _run_action_brief():
        try:
            result = await asyncio.to_thread(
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
            result = await asyncio.to_thread(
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
