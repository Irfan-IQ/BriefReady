"""Shared eligibility rules for client commitments and downstream recommendations."""

from app.schemas import ExtractedRequirement, RequirementStatus


def verified(req: ExtractedRequirement) -> bool:
    """Historical records have no verification field; retain their legacy behavior."""
    return not req.verification or req.verification.get("state") == "supported"


def accepted(req: ExtractedRequirement) -> bool:
    return req.status == RequirementStatus.CONFIRMED and verified(req)


def mandatory_capability(req: ExtractedRequirement) -> bool:
    return (accepted(req) and req.category.value in {"feature", "deliverable", "responsibility"}
            and req.polarity != "negative" and req.modality not in {"prohibited", "preferred", "optional", "conditional", "undecided"})


def eligible_task(req: ExtractedRequirement) -> bool:
    return (accepted(req) and req.polarity != "negative"
            and req.modality not in {"prohibited", "optional", "undecided"})
