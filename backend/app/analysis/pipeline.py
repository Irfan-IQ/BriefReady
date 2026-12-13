import asyncio
from uuid import uuid4

from app.analysis.comparison import compare_findings
from app.analysis.evidence import validate_evidence
from app.analysis.gemini_manager import GeminiServiceUnavailable
from app.analysis.gemini_provider import GeminiProvider, MockGeminiProvider
from app.analysis.models import GeminiExtraction, ReconciliationBatch, SpacyOutput
from app.analysis.normalization import normalize_plain_text
from app.analysis.questions import add_missing_decisions, generate_questions
from app.analysis.regex_extractor import extract_regex
from app.analysis.spacy_extractor import extract_spacy
from app.analysis.support import assess_support
from app.engines.action_brief import generate_action_brief
from app.engines.clarifications import rank_clarifications
from app.engines.contracts import (
    ActionBriefInput, ClarificationRankingInput, TechnologyRecommendationInput,
)
from app.engines.technology import rank_candidates
from app.schemas import AnalysisResponse, ClientInput, RequirementStatus
from app.titles import derive_chat_title, normalize_generated_title


async def analyze(client_input: ClientInput, gemini: GeminiProvider, project_context: str = "") -> AnalysisResponse:
    """Run independent extractors concurrently, then reconcile only real conflicts."""
    source = normalize_plain_text(client_input)
    outcomes = await asyncio.gather(
        gemini.extract(source.markdown, project_context) if project_context else gemini.extract(source.markdown),
        asyncio.to_thread(extract_spacy, source.markdown),
        asyncio.to_thread(extract_regex, source.markdown),
        return_exceptions=True,
    )
    names = ("gemini", "spacy", "regex")
    warnings: dict[str, list[str]] = {name: [] for name in names}
    for name, outcome in zip(names, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            warnings[name].append(f"Extractor failed: {type(outcome).__name__}")
    if isinstance(outcomes[0], GeminiServiceUnavailable):
        # A live provider must never be silently replaced with mock findings.
        raise outcomes[0]
    gemini_output = outcomes[0] if isinstance(outcomes[0], GeminiExtraction) else GeminiExtraction()
    spacy_output = outcomes[1] if isinstance(outcomes[1], SpacyOutput) else SpacyOutput()
    regex_output = outcomes[2] if isinstance(outcomes[2], list) else []
    warnings["spacy"].extend(spacy_output.warnings)

    comparison = compare_findings(source, {
        "gemini": gemini_output.findings,
        "spacy": spacy_output.findings,
        "regex": regex_output,
    }, warnings)
    conflict_questions: dict[str, str] = {}
    analysis_warnings: list[str] = []
    if isinstance(gemini, MockGeminiProvider):
        analysis_warnings.append("Gemini extraction is mocked; review findings before relying on this brief.")
    if any(isinstance(outcome, BaseException) for outcome in outcomes):
        analysis_warnings.append("One or more extractors failed; analysis may be incomplete.")
    if spacy_output.warnings:
        analysis_warnings.append("spaCy is using a reduced extraction mode.")
    if any(message.startswith("Rejected ") for result in comparison.extractor_results for message in result.warnings):
        analysis_warnings.append("Some extracted findings failed evidence or interpretation checks.")
    if comparison.conflicts and isinstance(outcomes[0], GeminiExtraction):
        try:
            reconciled: ReconciliationBatch = await gemini.reconcile(source.markdown, comparison.conflicts)
            actual = {item.topic: item for item in comparison.conflicts}
            for item in reconciled.conflicts:
                conflict = actual.get(item.topic)
                if conflict is None:
                    continue
                if item.question.strip():
                    conflict_questions[item.topic] = item.question
                if conflict.kind != "extractor_disagreement" or item.resolution != "prefer_supported" or not item.selected_quote:
                    continue
                selected = [finding for finding in conflict.findings if finding.evidence_quote == item.selected_quote and assess_support(finding).clear]
                supported_values = {finding.value.casefold() for finding in conflict.findings if assess_support(finding).clear}
                if len(selected) != 1 or len(supported_values) != 1:
                    continue
                evidence = validate_evidence(selected[0], source)
                target = next((requirement for requirement in comparison.requirements if requirement.statement == f"Conflicting statements about {item.topic}."), None)
                if evidence is not None and target is not None:
                    target.statement = selected[0].statement
                    target.status = RequirementStatus.CONFIRMED
                    target.evidence = [evidence]
                    target.confidence = selected[0].confidence
                    conflict_questions.pop(item.topic, None)
        except Exception as exc:
            comparison.extractor_results[0].warnings.append(f"Reconciliation failed: {type(exc).__name__}")
            analysis_warnings.append("Conflict reconciliation failed; conflicting findings remain unresolved.")

    requirements = add_missing_decisions(source.source_text, comparison.requirements)
    questions = generate_questions(requirements, conflict_questions)
    confirmed = [item for item in requirements if item.status == RequirementStatus.CONFIRMED]
    unresolved = [item for item in requirements if item.status == RequirementStatus.UNCLEAR]
    missing = [item for item in requirements if item.status == RequirementStatus.MISSING]
    brief_lines = ["# Draft brief", "", "## Confirmed", *([f"- {item.statement}" for item in confirmed] or ["- No details confirmed yet."])]
    if unresolved:
        brief_lines.extend(["", "## To be confirmed", *[f"- {item.statement}" for item in unresolved]])
    if missing:
        brief_lines.extend(["", "## Open decisions", *[f"- {item.statement}" for item in missing]])

    # Optional engines. A failure here must not destroy an otherwise successful
    # core analysis; the failure is reported as a warning instead.
    try:
        ranking = rank_clarifications(
            ClarificationRankingInput(questions=questions, requirements=requirements),
            source_text=source.source_text,
        )
        rank_by_id = {ranked.question_id: ranked for ranked in ranking.ranked}
        ranked_questions = []
        for question in questions:
            ranked = rank_by_id.get(question.id)
            if ranked is None:
                ranked_questions.append(question)
                continue
            priority = {"high": 1, "medium": 2, "low": 3}[ranked.priority_category]
            ranked_questions.append(question.model_copy(update={"priority": priority}))
        questions = sorted(
            ranked_questions,
            key=lambda item: (item.priority, 0 if item.blocking else 1),
        )
    except Exception as exc:
        analysis_warnings.append(f"Clarification ranking failed: {type(exc).__name__}")

    tasks = []
    try:
        blocking_question_ids = [question.id for question in questions if question.blocking]
        action_result = generate_action_brief(ActionBriefInput(
            requirements=requirements, clarification_question_ids=blocking_question_ids,
        ))
        tasks = action_result.ordered_tasks
    except Exception as exc:
        analysis_warnings.append(f"Action brief generation failed: {type(exc).__name__}")

    stack_candidates = []
    if client_input.project_type == "software":
        try:
            tech_result = rank_candidates(TechnologyRecommendationInput(
                project_type="software", requirements=requirements,
            ))
            stack_candidates = tech_result.ranked_candidates
        except Exception as exc:
            analysis_warnings.append(f"Technology recommendation failed: {type(exc).__name__}")

    return AnalysisResponse(
        analysis_id=str(uuid4()), chat_title=normalize_generated_title(gemini_output.title) or derive_chat_title(client_input.text),
        analysis_status="degraded" if analysis_warnings else "complete",
        warnings=analysis_warnings, input=client_input, requirements=requirements,
        extractor_results=comparison.extractor_results, questions=questions,
        tasks=tasks, stack_candidates=stack_candidates, brief_markdown="\n".join(brief_lines) + "\n",
    )
