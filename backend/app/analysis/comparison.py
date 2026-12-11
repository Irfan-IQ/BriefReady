from collections import defaultdict
from dataclasses import dataclass
import re

from app.analysis.evidence import validate_evidence
from app.analysis.models import Conflict, Finding, NormalizedInput
from app.schemas import ExtractedRequirement, ExtractorResult, RequirementStatus, SourceEvidence


_TOPIC_ALIASES = {
    "due date": "deadline", "launch date": "deadline", "delivery date": "deadline",
    "price": "budget", "cost": "budget", "payment budget": "budget",
    "site": "website", "web site": "website",
}
_VALUE_ALIASES = {"yes": "required", "included": "required", "include": "required", "no": "excluded", "not included": "excluded", "omit": "excluded"}


def canonical_topic(topic: str) -> str:
    cleaned = re.sub(r"[^\w: ]+", " ", topic.casefold()).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if cleaned.startswith("action:"):
        cleaned = cleaned.rsplit(":", 1)[-1]
    return _TOPIC_ALIASES.get(cleaned, cleaned)


def canonical_value(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", value.casefold().replace(",", "").strip())
    return _VALUE_ALIASES.get(cleaned, cleaned)


@dataclass(frozen=True)
class VerifiedFinding:
    finding: Finding
    evidence: SourceEvidence
    extractor: str


@dataclass
class ComparisonResult:
    requirements: list[ExtractedRequirement]
    extractor_results: list[ExtractorResult]
    conflicts: list[Conflict]


def compare_findings(source: NormalizedInput, extracted: dict[str, list[Finding]], warnings: dict[str, list[str]] | None = None) -> ComparisonResult:
    """Align by subject and explicit value; silence never creates a conflict."""
    warnings = {key: list(value) for key, value in (warnings or {}).items()}
    groups: dict[str, list[VerifiedFinding]] = defaultdict(list)
    extractor_results: list[ExtractorResult] = []
    for extractor in ("gemini", "spacy", "regex"):
        raw = extracted.get(extractor, [])
        accepted: list[ExtractedRequirement] = []
        messages = warnings.setdefault(extractor, [])
        for index, finding in enumerate(raw, 1):
            evidence = validate_evidence(finding, source)
            if evidence is None:
                messages.append(f"Rejected {finding.topic}: quote absent from original request")
                continue
            groups[canonical_topic(finding.topic)].append(VerifiedFinding(finding, evidence, extractor))
            accepted.append(ExtractedRequirement(
                id=f"{extractor}-{index}", category=finding.category, statement=finding.statement,
                status=RequirementStatus.UNCLEAR if finding.vague or extractor == "gemini" else RequirementStatus.CONFIRMED,
                confidence=finding.confidence, evidence=[evidence],
            ))
        extractor_results.append(ExtractorResult(extractor=extractor, requirements=accepted, warnings=messages))

    requirements: list[ExtractedRequirement] = []
    conflicts: list[Conflict] = []
    for index, (topic, items) in enumerate(groups.items(), 1):
        values = {canonical_value(item.finding.value) for item in items}
        explicit_values = values - {"unknown", "unspecified", "stated"}
        conflict = len(explicit_values) > 1
        if conflict:
            conflicts.append(Conflict(topic=topic, findings=[item.finding for item in items], sources=[item.extractor for item in items]))
        # Prefer source-grounded deterministic wording to a generated paraphrase.
        chosen = next((item for item in items if item.extractor == "regex"), None) or next((item for item in items if item.extractor == "spacy"), None) or items[0]
        evidence = list({(item.evidence.start, item.evidence.end): item.evidence for item in items}.values())
        vague = any(item.finding.vague for item in items)
        only_gemini = all(item.extractor == "gemini" for item in items)
        unscoped_number = topic.startswith("number:")
        status = RequirementStatus.UNCLEAR if conflict or vague or only_gemini or unscoped_number else RequirementStatus.CONFIRMED
        requirements.append(ExtractedRequirement(
            id=f"r{index}",
            category=chosen.finding.category,
            statement=f"Conflicting statements about {topic}." if conflict else chosen.finding.statement,
            status=status,
            confidence=0.95 if conflict else max(item.finding.confidence for item in items),
            evidence=evidence,
        ))
    return ComparisonResult(requirements, extractor_results, conflicts)
