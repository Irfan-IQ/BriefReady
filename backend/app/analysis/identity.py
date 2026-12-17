"""Conservative cross-run identities stored in existing analysis JSON records.

Paraphrases and changed constraints need semantic review; they are never merged
from lexical similarity alone. Historical runs remain readable without a migration.
"""

import re
from uuid import NAMESPACE_URL, uuid5

from app.schemas import AnalysisResponse, ExtractedRequirement


def _key(req: ExtractedRequirement) -> tuple[str, str, str, str]:
    statement = re.sub(r"\s+", " ", req.statement.casefold()).strip(" .")
    return (statement, req.category.value, req.modality or "", req.polarity or "")


def _topic(req: ExtractedRequirement) -> set[str]:
    aliases = {"ordering": "order", "orders": "order", "ordered": "order",
               "customers": "customer", "accounts": "account", "deliveries": "delivery"}
    words = (aliases.get(word, word) for word in re.findall(r"[a-z]{4,}", req.statement.casefold()))
    return set(words) - {"should", "could", "would", "must", "have", "with", "from", "that", "this",
                         "remove", "exclude", "without", "online", "place", "able", "need", "want"}


def assign_stable_ids(current: AnalysisResponse, previous: list[AnalysisResponse], scope: str) -> AnalysisResponse:
    exact: dict[tuple[str, str, str, str], tuple[str, str]] = {}
    older: list[ExtractedRequirement] = []
    for response in previous:
        for req in response.requirements:
            stable = req.stable_id or str(uuid5(NAMESPACE_URL, f"briefready:{scope}:{response.analysis_id}:{req.id}"))
            exact[_key(req)] = (stable, req.status.value)
            older.append(req)
    updated = []
    for req in current.requirements:
        key = _key(req)
        if key in exact:
            stable, prior_status = exact[key]
            updated.append(req.model_copy(update={"stable_id": stable,
                                          "change_type": "unchanged" if prior_status == req.status.value else "clarified"}))
            continue
        topic = _topic(req)
        possible = any(
            old.category == req.category and topic and _topic(old) and
            len(topic & _topic(old)) / len(topic | _topic(old)) >= 0.5
            for old in older
        )
        updated.append(req.model_copy(update={
            "stable_id": str(uuid5(NAMESPACE_URL, f"briefready:{scope}:{current.analysis_id}:{req.id}")),
            "change_type": "possible_change" if possible else "new",
        }))
    possible = sum(item.change_type == "possible_change" for item in updated)
    warnings = list(current.warnings)
    if possible:
        warnings.append(f"{possible} requirement(s) may change earlier project scope; review prior evidence before accepting them.")
    return current.model_copy(update={"requirements": updated, "warnings": warnings,
                              "analysis_status": "degraded" if possible and current.analysis_status == "complete"
                              else current.analysis_status})
