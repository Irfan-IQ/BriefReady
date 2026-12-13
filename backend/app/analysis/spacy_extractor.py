from functools import lru_cache
import re

import spacy
from spacy.language import Language

from app.analysis.models import Finding, SpacyOutput
from app.schemas import RequirementCategory


_ACTION_VERBS = {"build", "create", "make", "design", "include", "add", "provide", "write", "launch", "deliver", "support", "send", "reserve", "browse", "view", "check", "place", "order", "update", "manage", "accept", "process", "pay"}
_VAGUE = {"modern", "simple", "quickly", "asap", "soon", "easy", "fast", "maybe", "perhaps"}
_NEGATIVE = {"no", "not", "never", "without", "don't", "cannot", "can't"}
_FALLBACK_OBJECTS = {
    "website", "site", "page", "pages", "app", "application", "platform", "system",
    "content", "copy", "images", "photos", "products", "product", "stock", "inventory",
    "payments", "payment", "ordering", "booking", "reservations", "orders", "order",
    "collections", "collection", "prices", "price", "accounts", "account", "cards", "card",
}


@lru_cache
def _nlp() -> Language:
    try:
        return spacy.load("en_core_web_sm")
    except OSError:
        nlp = spacy.blank("en")
        nlp.add_pipe("sentencizer")
        ruler = nlp.add_pipe("entity_ruler")
        ruler.add_patterns([
            {"label": "DATE", "pattern": [{"LOWER": {"IN": ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]}}, {"LIKE_NUM": True}, {"TEXT": ",", "OP": "?"}, {"LIKE_NUM": True, "OP": "?"}]},
            {"label": "MONEY", "pattern": [{"TEXT": {"REGEX": r"^[\$€£₹]$"}}, {"LIKE_NUM": True}]},
        ])
        return nlp


def extract_spacy(text: str, nlp: Language | None = None) -> SpacyOutput:
    """Use parser/NER when available, with conservative token-level fallback."""
    nlp = nlp or _nlp()
    doc = nlp(text)
    result = SpacyOutput()
    if not doc.has_annotation("DEP"):
        result.warnings.append("en_core_web_sm unavailable: verb-object extraction uses token fallback")
    result.entities = [(entity.text, entity.label_) for entity in doc.ents]
    for entity in doc.ents:
        if entity.label_ == "DATE":
            preceding = text[max(0, entity.start_char - 32):entity.start_char].casefold()
            date_topic = "deadline" if re.search(r"\b(?:deadline|launch|due|deliver|by)\b", preceding) else f"date:{entity.start_char}"
            result.findings.append(Finding(
                topic=date_topic, value=entity.text.casefold(), category=RequirementCategory.DEADLINE if date_topic == "deadline" else RequirementCategory.OTHER,
                statement=f"Date mentioned: {entity.text}.", evidence_quote=entity.text,
                start=entity.start_char, end=entity.end_char,
                confidence=0.85, vague=not bool(re.search(r"\b\d{4}\b", entity.text)),
            ))

    seen: set[tuple[str, str]] = set()
    for sentence in doc.sents:
        sentence_text = sentence.text.strip()
        if not sentence_text:
            continue
        lower = sentence_text.casefold()
        if any(re.search(rf"\b{term}\b", lower) for term in ("must", "cannot", "only", "without")):
            result.findings.append(Finding(
                topic=f"constraint:{sentence.start_char}", value="stated", category=RequirementCategory.CONSTRAINT,
                statement=sentence_text, evidence_quote=sentence_text, confidence=0.85,
                start=text.find(sentence_text, sentence.start_char), end=text.find(sentence_text, sentence.start_char) + len(sentence_text),
                vague=bool(re.search(r"\b(?:maybe|perhaps|might|unsure)\b|not sure", lower)),
            ))
        vague_terms = [word for word in _VAGUE if re.search(rf"\b{re.escape(word)}\b", lower)]
        if vague_terms:
            term = sorted(vague_terms, key=lambda word: lower.index(word))[0]
            match = re.search(rf"\b{re.escape(term)}\b", sentence_text, re.IGNORECASE)
            assert match is not None
            quote = match.group()
            key = ("vague", quote.casefold())
            if key not in seen:
                result.findings.append(Finding(
                    topic=f"meaning:{term}", value="unspecified", category=RequirementCategory.CONSTRAINT,
                    statement=f"The meaning of '{quote}' needs clarification.", evidence_quote=quote,
                    start=sentence.start_char + match.start(), end=sentence.start_char + match.end(),
                    confidence=0.95, vague=True,
                ))
                seen.add(key)

        for token in sentence:
            verb = token.lemma_.casefold() if token.lemma_ else token.text.casefold()
            if verb not in _ACTION_VERBS:
                continue
            object_token = next((child for child in token.children if child.dep_ in {"dobj", "obj", "attr", "oprd"}), None) if doc.has_annotation("DEP") else None
            if object_token is None:
                following = [item for item in sentence if item.i > token.i and not item.is_punct and item.text.casefold() not in {"a", "an", "the", "to", "our", "your", "us"}]
                # Without POS tags, selecting the next word guesses that an
                # adjective is a noun (e.g. 'add new'). Leave such findings to
                # the LLM instead of confirming an incomplete requirement.
                object_token = next((item for item in following if item.pos_ in {"NOUN", "PROPN"}), None)
                if object_token is None and not doc.has_annotation("POS"):
                    object_token = next((item for item in following if item.text.casefold() in _FALLBACK_OBJECTS), None)
            if object_token is None:
                continue
            object_text = object_token.text
            previous = doc[object_token.i - 1] if object_token.i > token.i + 1 else None
            if previous is not None and previous.text.casefold() in {"online", "contact", "booking", "mobile", "web", "credit", "debit"}:
                object_text = f"{previous.text} {object_text}"
            if not doc.has_annotation("DEP") and object_token.text.casefold() in {"online", "contact", "booking", "mobile", "web"}:
                next_token = doc[object_token.i + 1] if object_token.i + 1 < sentence.end else None
                if next_token is not None and next_token.is_alpha:
                    object_text = f"{object_text} {next_token.text}"
                    object_token = next_token
            result.verb_object_pairs.append((verb, object_text))
            result.candidate_tasks.append(f"{verb.capitalize()} {object_text}")
            quote = text[token.idx : object_token.idx + len(object_token.text)] if token.idx <= object_token.idx else sentence_text
            if not quote or quote not in text:
                continue
            topic = f"action:{verb}:{object_text.casefold()}"
            key = (topic, quote)
            if key in seen:
                continue
            seen.add(key)
            negators = [item for item in sentence if max(sentence.start, token.i - 3) <= item.i < token.i and item.text.casefold() in _NEGATIVE]
            negated = bool(negators)
            if negated:
                quote = text[negators[-1].idx : object_token.idx + len(object_token.text)]
            quote_start = negators[-1].idx if negated else token.idx
            result.findings.append(Finding(
                topic=topic, value="excluded" if negated else "required",
                category=RequirementCategory.DEADLINE if verb == "launch" else RequirementCategory.FEATURE,
                statement=f"{'Do not ' if negated else ''}{verb} {object_text}.",
                evidence_quote=quote, start=quote_start, end=object_token.idx + len(object_token.text), confidence=0.76,
            ))
    return result
