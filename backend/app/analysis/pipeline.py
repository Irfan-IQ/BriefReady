import asyncio
from uuid import uuid4

from app.analysis.comparison import compare_findings
from app.analysis.gemini_provider import GeminiProvider
from app.analysis.models import GeminiExtraction, ReconciliationBatch, SpacyOutput
from app.analysis.normalization import normalize_plain_text
from app.analysis.questions import add_missing_decisions, generate_questions
from app.analysis.regex_extractor import extract_regex
from app.analysis.spacy_extractor import extract_spacy
from app.schemas import AnalysisResponse, ClientInput, RequirementStatus


async def analyze(client_input: ClientInput, gemini: GeminiProvider) -> AnalysisResponse:
    """Run independent extractors concurrently, then reconcile only real conflicts."""
    source = normalize_plain_text(client_input)
    outcomes = await asyncio.gather(
        gemini.extract(source.markdown),
        asyncio.to_thread(extract_spacy, source.markdown),
        asyncio.to_thread(extract_regex, source.markdown),
        return_exceptions=True,
    )
    names = ("gemini", "spacy", "regex")
    warnings: dict[str, list[str]] = {name: [] for name in names}
    for name, outcome in zip(names, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            warnings[name].append(f"Extractor failed: {type(outcome).__name__}")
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
    if comparison.conflicts and isinstance(outcomes[0], GeminiExtraction):
        try:
            reconciled: ReconciliationBatch = await gemini.reconcile(source.markdown, comparison.conflicts)
            actual_topics = {item.topic for item in comparison.conflicts}
            conflict_questions = {item.topic: item.question for item in reconciled.conflicts if item.topic in actual_topics and item.question.strip()}
        except Exception as exc:
            comparison.extractor_results[0].warnings.append(f"Reconciliation failed: {type(exc).__name__}")

    requirements = add_missing_decisions(source.source_text, comparison.requirements)
    questions = generate_questions(requirements, conflict_questions)
    confirmed = [item for item in requirements if item.status == RequirementStatus.CONFIRMED]
    unresolved = [item for item in requirements if item.status != RequirementStatus.CONFIRMED]
    brief_lines = ["# Draft brief", "", "## Confirmed", *([f"- {item.statement}" for item in confirmed] or ["- No details confirmed yet."])]
    if unresolved:
        brief_lines.extend(["", "## To be confirmed", *[f"- {item.statement}" for item in unresolved]])
    return AnalysisResponse(
        analysis_id=str(uuid4()), input=client_input, requirements=requirements,
        extractor_results=comparison.extractor_results, questions=questions,
        tasks=[], stack_candidates=[], brief_markdown="\n".join(brief_lines) + "\n",
    )
