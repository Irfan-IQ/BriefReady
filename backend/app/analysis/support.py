"""Conservative checks for whether a finding follows from its own quoted text."""

from dataclasses import dataclass
from functools import lru_cache
import re

from app.analysis.models import Finding
from app.schemas import RequirementCategory


_NEGATIVE = re.compile(r"\b(?:no|not|never|without|don['’]t|cannot|can['’]t|exclude|omit|remove)\b", re.I)
_REQUEST = re.compile(r"\b(?:need|want|must|should|include|add|build|create|make|provide|write|deliver|support|require|use|allow|accept|launch|have|has|looking to (?:get|have))\b", re.I)
_VAGUE = re.compile(r"\b(?:modern|simple|quickly|asap|soon|maybe|perhaps|might|unsure|roughly|about)\b|not sure", re.I)
_STOP = {"a", "an", "the", "we", "our", "your", "you", "client", "it", "is", "are", "to", "for", "of", "with", "by", "and", "or", "please", "should", "must", "will", "be", "include", "includes", "exclude", "omit", "remove", "required", "requirement", "excluded", "do", "not",
         "i", "s", "their", "they", "them", "my", "me", "this", "that", "have", "has", "been", "being", "can", "could", "able", "would", "like", "want", "need", "enable", "allow"}

# Only grammatical variants and narrow synonyms: content nouns still have to
# occur in the quote. Do not treat semantic topic labels as evidence claims.
_WORD_FORMS = {
    "developed": "develop", "developing": "develop", "development": "develop",
    "browsing": "browse", "checking": "check", "ordering": "order",
    "placing": "place", "adding": "add", "updating": "update",
}


def content_tokens(value: str) -> set[str]:
    words = (_WORD_FORMS.get(word, word) for word in re.findall(r"[a-z0-9]+", value.casefold()) if word not in _STOP)
    return {_lemmatize(word) for word in words}


@lru_cache(maxsize=4096)
def _lemmatize(word: str) -> str:
    """Lemma-based collapse using spaCy when available, suffix-strip otherwise.

    Keeps the function pure and cache-friendly so verify_brief can call it in a
    hot loop without paying for spaCy initialization per token.
    """
    from app.analysis.spacy_extractor import _nlp  # local import to avoid cycle
    try:
        doc = _nlp()(word)
        if doc.has_annotation("LEMMA") and doc[0].lemma_:
            return doc[0].lemma_.casefold()
    except Exception:
        pass
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("ing") and len(word) > 5:
        return word[:-3]
    if word.endswith("ed") and len(word) > 4:
        return word[:-2]
    if word.endswith("s") and len(word) > 4:
        return word[:-1]
    return word


@dataclass(frozen=True)
class Support:
    clear: bool
    contradicted: bool = False


def assess_support(finding: Finding) -> Support:
    """High precision gate for generated claims; uncertainty stays Unclear."""
    quote = finding.evidence_quote
    value = finding.value.casefold().strip()
    if finding.vague or _VAGUE.search(quote):
        return Support(clear=False)
    negative = bool(_NEGATIVE.search(quote))
    subject = finding.topic.rsplit(":", 1)[-1] if finding.topic.startswith("action:") else finding.topic
    quote_tokens = content_tokens(quote)
    if value in {"required", "yes", "included"}:
        if negative:
            return Support(clear=False, contradicted=True)
        if not _REQUEST.search(quote):
            return Support(clear=False)
    elif value in {"excluded", "no", "not included"}:
        if not negative:
            return Support(clear=False, contradicted=bool(_REQUEST.search(quote)))
    elif value in {"unknown", "unspecified", "stated"}:
        return Support(clear=False)
    else:
        value_tokens = content_tokens(value)
        money_value = re.fullmatch(r"(?:\$|usd\s?)[\d,]+(?:\.\d+)?", value)
        money_matches = bool(money_value and re.sub(r"\D", "", value) == re.sub(r"\D", "", quote))
        if value_tokens and not value_tokens <= quote_tokens and not money_matches:
            return Support(clear=False)
        if finding.category == RequirementCategory.DEADLINE:
            if not re.search(r"\b(?:deadline|launch|due|deliver|by)\b", quote, re.I):
                return Support(clear=False)
            if re.search(r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}\b", quote, re.I) and not re.search(r"\b\d{4}\b", quote):
                return Support(clear=False)
        elif finding.category == RequirementCategory.CONSTRAINT and subject == "budget" and not re.search(r"\b(?:budget|cost|price|limit|maximum)\b", quote, re.I):
            return Support(clear=False)
    statement_tokens = content_tokens(finding.statement)
    # A generated statement may rearrange grammar, but cannot introduce a new content noun.
    if statement_tokens and not statement_tokens <= quote_tokens:
        return Support(clear=False)
    return Support(clear=True)
