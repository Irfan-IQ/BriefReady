import re

from app.analysis.models import Finding
from app.schemas import RequirementCategory


_DATE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(?:,?\s+\d{4})?)\b",
    re.IGNORECASE,
)
_MONEY = re.compile(r"(?:[$€£₹]\s?\d[\d,]*(?:\.\d{1,2})?|\b(?:USD|EUR|GBP|INR)\s?\d[\d,]*(?:\.\d{1,2})?)", re.IGNORECASE)
_DURATION = re.compile(r"\b\d+(?:\.\d+)?\s*(?:business\s+)?(?:hours?|days?|weeks?|months?|years?)\b", re.IGNORECASE)
_QUANTITY = re.compile(r"\b\d+\s+(?:pages?|screens?|users?|items?|products?|locations?|revisions?|features?)\b", re.IGNORECASE)
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")


def extract_regex(text: str) -> list[Finding]:
    """Return deterministic explicit values, avoiding nested duplicate matches."""
    findings: list[Finding] = []
    occupied: list[tuple[int, int]] = []
    patterns = [
        (_DATE, "deadline", RequirementCategory.DEADLINE),
        (_MONEY, "budget", RequirementCategory.CONSTRAINT),
        (_DURATION, "duration", RequirementCategory.CONSTRAINT),
        (_QUANTITY, "quantity", RequirementCategory.CONSTRAINT),
        (_NUMBER, "number", RequirementCategory.CONSTRAINT),
    ]
    for pattern, topic, category in patterns:
        for match in pattern.finditer(text):
            if any(match.start() < end and start < match.end() for start, end in occupied):
                continue
            quote = match.group()
            occupied.append(match.span())
            before = text[max(0, match.start() - 32):match.start()].casefold()
            sentence_start = max(text.rfind(".", 0, match.start()), text.rfind("\n", 0, match.start())) + 1
            sentence_end = min((end for end in (text.find(".", match.end()), text.find("\n", match.end())) if end >= 0), default=len(text))
            sentence = text[sentence_start:sentence_end].casefold()
            alternative = bool(re.search(r"\b(?:between|from|or)\b", sentence))
            if topic == "quantity":
                specific_topic = f"quantity:{quote.split()[-1].casefold().rstrip('s')}"
            elif topic == "number":
                specific_topic = f"number:{match.start()}"
            elif topic == "budget" and not re.search(r"\b(?:budget|cost|price|limit|maximum)\b", before):
                specific_topic = f"budget:{match.start()}"
            elif topic == "duration" and not re.search(r"\b(?:duration|timeline|deadline)\b", before):
                specific_topic = f"duration:{match.start()}"
            elif topic == "deadline" and not re.search(r"\b(?:deadline|launch|due|deliver|by)\b", before):
                specific_topic = f"date:{match.start()}"
            else:
                specific_topic = topic
            if alternative and topic in {"budget", "deadline", "duration", "quantity"}:
                specific_topic = f"{topic}:alternative:{match.start()}"
            inferred_category = RequirementCategory.OTHER if specific_topic.startswith(("date:", "budget:")) else category
            label = "date mentioned" if specific_topic.startswith("date:") else ("amount mentioned" if specific_topic.startswith("budget:") else topic)
            findings.append(Finding(
                topic=specific_topic,
                value=re.sub(r"\s+", " ", quote.casefold().replace(",", "")).strip(),
                category=inferred_category,
                statement=f"Explicit {label}: {quote}.",
                evidence_quote=quote,
                start=match.start(), end=match.end(),
                confidence=0.99,
                vague=alternative or bool(topic == "deadline" and re.search(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}\b", quote, re.IGNORECASE) and not re.search(r"\d{4}", quote)),
            ))
    return sorted(findings, key=lambda item: text.find(item.evidence_quote))
