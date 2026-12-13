from uuid import uuid4

from app.analysis.gemini_manager import GeminiServiceUnavailable
from app.analysis.gemini_provider import GeminiProvider, MockGeminiProvider
from app.analysis.models import GeminiBrief
from app.analysis.normalization import normalize_plain_text
from app.engines.action_brief import generate_action_brief
from app.engines.contracts import ActionBriefInput, TechnologyRecommendationInput
from app.engines.technology import rank_candidates
from app.schemas import AnalysisResponse, ClientInput, ExtractedRequirement, ExtractorResult, SourceEvidence
from app.titles import derive_chat_title, normalize_generated_title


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


async def analyze(client_input: ClientInput, gemini: GeminiProvider, project_context: str = "") -> AnalysisResponse:
    """Display the LLM's final brief, classifications, and questions unchanged."""
    source = normalize_plain_text(client_input)
    try:
        output = await gemini.extract(source.markdown, project_context) if project_context else await gemini.extract(source.markdown)
        if not isinstance(output, GeminiBrief) or not output.brief_markdown.strip():
            raise ValueError("The LLM did not return a final brief")
        requirements = _requirements(output, source.source_text, source.source_id)
    except GeminiServiceUnavailable:
        raise
    except Exception as exc:
        # Never manufacture a rule-based brief after a failed model response.
        raise GeminiServiceUnavailable("The LLM could not generate a valid brief; please try again.") from exc

    warnings = []
    if isinstance(gemini, MockGeminiProvider):
        warnings.append("Preview mode: this is a mock response; no LLM generated this brief.")

    # Downstream recommendations never rewrite the model's brief or findings.
    tasks = []
    try:
        tasks = generate_action_brief(ActionBriefInput(
            requirements=requirements,
            clarification_question_ids=[question.id for question in output.questions if question.blocking],
        )).ordered_tasks
    except Exception as exc:
        warnings.append(f"Action brief generation failed: {type(exc).__name__}")

    stack_candidates = []
    if client_input.project_type == "software":
        try:
            stack_candidates = rank_candidates(TechnologyRecommendationInput(
                project_type="software", requirements=requirements,
            )).ranked_candidates
        except Exception as exc:
            warnings.append(f"Technology recommendation failed: {type(exc).__name__}")

    return AnalysisResponse(
        analysis_id=str(uuid4()), chat_title=normalize_generated_title(output.title) or derive_chat_title(client_input.text),
        analysis_status="degraded" if warnings else "complete", warnings=warnings,
        input=client_input, requirements=requirements,
        extractor_results=[ExtractorResult(extractor="gemini", requirements=requirements)],
        questions=output.questions, tasks=tasks, stack_candidates=stack_candidates,
        brief_markdown=output.brief_markdown,
    )
