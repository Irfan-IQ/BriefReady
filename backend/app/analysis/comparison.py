from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
import re

from app.analysis.evidence import validate_evidence
from app.analysis.models import Conflict, Finding, NormalizedInput
from app.analysis.support import Support, assess_support, content_tokens
from app.schemas import ExtractedRequirement, ExtractorResult, RequirementStatus, SourceEvidence


_TOPIC_ALIASES = {
    "due date": "deadline", "launch date": "deadline", "delivery date": "deadline",
    "price": "budget", "cost": "budget", "payment budget": "budget",
    "site": "website", "web site": "website", "webpage": "website",
    "checkout": "online payment", "payment flow": "online payment",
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
    if cleaned in _VALUE_ALIASES:
        return _VALUE_ALIASES[cleaned]
    money = re.fullmatch(r"(?:\$|usd\s?)(\d+(?:\.\d+)?)", cleaned)
    if money:
        return f"usd:{money.group(1)}"
    for pattern in ("%B %d %Y", "%Y-%m-%d", "%B %d, %Y"):
        try:
            return datetime.strptime(value.strip(), pattern).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return cleaned


def _topic_tokens(topic: str) -> set[str]:
    return {token[:-1] if token.endswith("s") and len(token) > 4 else token for token in re.findall(r"[a-z0-9]+", topic) if token not in {"feature", "requirement", "action"}}


def _same_subject(left: str, right: str, current: "VerifiedFinding", candidate: "VerifiedFinding") -> bool:
    if left == right:
        return True
    left_tokens, right_tokens = _topic_tokens(left), _topic_tokens(right)
    if left_tokens and right_tokens and left_tokens == right_tokens:
        return True
    # Parser candidates often cover just part of the LLM's supporting clause.
    # Merge only when the complete parser claim is contained in the supported
    # LLM claim, so separate actions in a shared sentence remain separate.
    if {current.extractor, candidate.extractor} == {"gemini", "spacy"}:
        llm, parser = (current, candidate) if current.extractor == "gemini" else (candidate, current)
        if (llm.support.clear and not parser.finding.vague
                and llm.finding.value == parser.finding.value
                and llm.evidence.start <= parser.evidence.start
                and parser.evidence.end <= llm.evidence.end
                and content_tokens(parser.finding.statement) <= content_tokens(llm.finding.statement)):
            return True
    # Exact shared wording can bridge extractor-specific labels, while category
    # and content-word overlap prevent merging unrelated facts in one sentence.
    if current.finding.category != candidate.finding.category or current.evidence.quote != candidate.evidence.quote:
        return False
    if current.finding.vague or candidate.finding.vague:
        return True
    left_words = _topic_tokens(current.finding.statement.casefold())
    right_words = _topic_tokens(candidate.finding.statement.casefold())
    return bool(left_words and right_words and len(left_words & right_words) / len(left_words | right_words) >= 0.6)


@dataclass(frozen=True)
class VerifiedFinding:
    finding: Finding
    evidence: SourceEvidence
    extractor: str
    support: Support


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
            support = assess_support(finding)
            if support.contradicted:
                messages.append(f"Rejected {finding.topic}: interpretation contradicts quoted wording")
                continue
            verified = VerifiedFinding(finding, evidence, extractor, support)
            topic = canonical_topic(finding.topic)
            matched = next((key for key, existing in groups.items() if _same_subject(key, topic, existing[0], verified)), None)
            groups[matched or topic].append(verified)
            accepted.append(ExtractedRequirement(
                id=f"{extractor}-{index}", category=finding.category, statement=finding.statement,
                status=RequirementStatus.UNCLEAR if finding.vague or (extractor == "gemini" and not support.clear) else RequirementStatus.CONFIRMED,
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
            explicit = [item for item in items if canonical_value(item.finding.value) in explicit_values]
            clearly_opposed = all(item.support.clear or (item.extractor == "regex" and not item.finding.vague) for item in explicit)
            distinct_quotes = len({(item.evidence.start, item.evidence.end) for item in explicit}) > 1
            kind = "client_contradiction" if clearly_opposed and distinct_quotes else "extractor_disagreement"
            conflicts.append(Conflict(topic=topic, findings=[item.finding for item in items], sources=[item.extractor for item in items], kind=kind))
        # Keep precise numeric values, but prefer a supported complete LLM
        # statement over a parser's abbreviated verb/object candidate.
        chosen = next((item for item in items if item.extractor == "regex"), None) or next((item for item in items if item.extractor == "gemini" and item.support.clear), None) or next((item for item in items if item.extractor == "spacy"), None) or items[0]
        evidence = list({(item.evidence.start, item.evidence.end): item.evidence for item in items}.values())
        vague = any(item.finding.vague for item in items)
        only_gemini = all(item.extractor == "gemini" for item in items)
        unscoped_number = topic.startswith("number:")
        status = RequirementStatus.UNCLEAR if conflict or vague or (only_gemini and not any(item.support.clear for item in items)) or unscoped_number else RequirementStatus.CONFIRMED
        requirements.append(ExtractedRequirement(
            id=f"r{index}",
            category=chosen.finding.category,
            statement=f"Conflicting statements about {topic}." if conflict else chosen.finding.statement,
            status=status,
            confidence=0.95 if conflict else max(item.finding.confidence for item in items),
            evidence=evidence,
        ))
    return ComparisonResult(requirements, extractor_results, conflicts)
