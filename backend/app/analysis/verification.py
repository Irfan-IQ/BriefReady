"""Independent grounding signals. Never mutate or replace LLM-authored output.

Extractor silence is not evidence of hallucination. These checks detect concrete
value mismatches, changed action polarity, and novel entities/capabilities. They
do not prove general semantic entailment or replace a person's review.
"""

import re

from app.analysis.evidence import validate_evidence
from app.analysis.models import Finding, NormalizedInput, SpacyOutput
from app.analysis.regex_extractor import extract_regex
from app.analysis.spacy_extractor import extract_spacy
from app.analysis.support import content_tokens
from app.analysis.comparison import canonical_value
from app.schemas import ExtractedRequirement, ExtractorResult, RequirementStatus, VerificationIssue, VerificationReport


_CONCEPTS = {"inventory": "stock", "catalog": "collection", "catalogue": "collection", "purchase": "order", "site": "website", "storefront": "website"}
_OPEN_SECTION = re.compile(r"\b(?:open|missing|unclear|unresolved|questions?|assumptions?|recommendations?|suggestions?|next steps|to be confirmed)\b", re.I)


def _concepts(text: str) -> set[str]:
    return {_CONCEPTS.get(token, token) for token in content_tokens(text)}


def _assertions(markdown: str) -> str:
    """Recommendations and unanswered questions are not confirmed client claims."""
    lines = []
    unresolved_level = None
    for line in markdown.splitlines():
        heading = re.match(r"^(#{1,6})\s+(.+)", line.strip())
        if heading:
            level = len(heading[1])
            if unresolved_level is not None and level <= unresolved_level:
                unresolved_level = None
            if _OPEN_SECTION.search(heading[2]):
                unresolved_level = level
            if unresolved_level is None:
                lines.append(heading[2])
            continue
        if unresolved_level is not None or line.rstrip().endswith("?"):
            continue
        if re.search(r"\b(?:recommend|suggest|could|might|for example|e\.g\.)\b", line, re.I):
            continue
        lines.append(re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line))
    return "\n".join(lines)


def _fact_key(item: Finding) -> tuple[str, str] | None:
    topic = item.topic.split(":")[0]
    value = canonical_value(item.evidence_quote)
    if topic in {"deadline", "date"}:
        return "date", value
    if topic == "budget":
        value = re.sub(r"\s+", "", value)
        for symbol, code in (("$", "usd"), ("€", "eur"), ("£", "gbp"), ("₹", "inr")):
            value = value.replace(symbol, code)
        return "money", value.replace(":", "")
    if topic == "duration":
        duration = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(business\s+)?(hours?|days?|weeks?|months?|years?)", value)
        if duration and not duration.group(2) and duration.group(3).rstrip("s") in {"hour", "day", "week"}:
            factor = {"hour": 1, "day": 24, "week": 168}[duration.group(3).rstrip("s")]
            return "duration_hours", str(float(duration.group(1)) * factor)
        return topic, " ".join(sorted(content_tokens(value)))
    if topic == "quantity":
        return topic, " ".join(sorted(content_tokens(value)))
    # Bare digits include Markdown list numbers and technology versions.
    return None


def _actions(output: SpacyOutput) -> dict[tuple[str, str], list[Finding]]:
    result = {}
    for item in output.findings:
        if not item.topic.startswith("action:") or item.vague:
            continue
        _, verb, subject = item.topic.split(":", 2)
        key = (verb, " ".join(sorted(_concepts(subject))))
        result.setdefault(key, []).append(item)
    return result


def verify_brief(source: NormalizedInput, brief: str, requirements: list[ExtractedRequirement],
                 spacy_source: SpacyOutput | BaseException, regex_source: list[Finding] | BaseException,
                 project_context: str = "") -> tuple[VerificationReport, list[ExtractorResult]]:
    report = VerificationReport()
    results = []
    for name, outcome in (("spacy", spacy_source), ("regex", regex_source)):
        messages = [f"{name} verification unavailable ({type(outcome).__name__})."] if isinstance(outcome, BaseException) else []
        findings = [] if messages else (outcome.findings if isinstance(outcome, SpacyOutput) else outcome)
        if isinstance(outcome, SpacyOutput):
            messages.extend(outcome.warnings)
        report.limitations.extend(messages)
        candidates = []
        for index, finding in enumerate(findings, 1):
            evidence = validate_evidence(finding, source)
            if evidence is not None:
                candidates.append(ExtractedRequirement(
                    id=f"{name}-{index}", category=finding.category, statement=finding.statement,
                    status=RequirementStatus.UNCLEAR if finding.vague else RequirementStatus.CONFIRMED,
                    confidence=finding.confidence, evidence=[evidence],
                ))
        results.append(ExtractorResult(extractor=name, requirements=candidates, warnings=messages))

    known_text = source.source_text + "\n" + project_context
    known_concepts = _concepts(known_text)
    known_facts = set()
    if not isinstance(regex_source, BaseException):
        known_facts = {_fact_key(item) for item in regex_source + extract_regex(project_context)}
    source_actions = _actions(spacy_source) if isinstance(spacy_source, SpacyOutput) else {}
    locations = [(None, _assertions(brief), known_text)] + [
        (item.id, item.statement, "\n".join(e.quote for e in item.evidence))
        for item in requirements if item.status == RequirementStatus.CONFIRMED
    ]
    seen = set()

    def flag(checker, kind, message, quote, requirement_id, source_quote=None):
        key = (checker, kind, quote, requirement_id)
        if key not in seen:
            seen.add(key)
            report.issues.append(VerificationIssue(checker=checker, kind=kind, message=message,
                                generated_quote=quote, requirement_id=requirement_id, source_quote=source_quote))

    for requirement_id, text, evidence_text in locations:
        if not isinstance(regex_source, BaseException):
            supported_facts = known_facts if requirement_id is None else {_fact_key(item) for item in extract_regex(evidence_text)}
            for item in extract_regex(text):
                key = _fact_key(item)
                if key is not None and key not in supported_facts:
                    flag("regex", "unsupported_value", f"The stated value {item.evidence_quote!r} is not supported by the source for this claim.",
                         item.evidence_quote, requirement_id, evidence_text if requirement_id else None)
        if isinstance(spacy_source, BaseException):
            continue
        try:
            generated = extract_spacy(text)
        except Exception as exc:
            message = f"spaCy could not check part of the brief ({type(exc).__name__})."
            if message not in report.limitations:
                report.limitations.append(message)
            continue
        for entity, label in generated.entities:
            if label in {"ORG", "PRODUCT", "PERSON", "GPE", "LOC"} and _concepts(entity) - known_concepts:
                flag("spacy", "unsupported_entity", f"The named entity {entity!r} was not found in the client request or supplied context.", entity, requirement_id)
        for key, findings in _actions(generated).items():
            originals = source_actions.get(key, [])
            for finding in findings:
                if originals and all(item.value != finding.value for item in originals):
                    flag("spacy", "contradiction", "This action reverses an explicit instruction in the client request.",
                         finding.evidence_quote, requirement_id, originals[0].evidence_quote)
                elif not originals and _concepts(key[1]) - known_concepts:
                    flag("spacy", "unverified_capability", "This capability introduces an object that was not found in the client request or context; review whether it is an assumption.",
                         finding.evidence_quote, requirement_id)
    report.status = "needs_review" if report.issues else "limited" if report.limitations else "passed"
    return report, results
