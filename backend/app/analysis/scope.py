"""Shared eligibility rules for client commitments and downstream recommendations."""

from app.schemas import ExtractedRequirement, RequirementStatus


def verified(req: ExtractedRequirement) -> bool:
    """Historical records have no verification field; retain their legacy behavior."""
    return not req.verification or req.verification.get("state") == "supported"


def accepted(req: ExtractedRequirement) -> bool:
    return req.status == RequirementStatus.CONFIRMED and verified(req)


def clarification_accepted(req: ExtractedRequirement) -> bool:
    """Clarification-derived commitments must have explicit verification support and evidence."""
    return (
        req.status == RequirementStatus.CONFIRMED
        and bool(req.evidence)
        and bool(req.verification)
        and req.verification.get("state") == "supported"
    )


def mandatory_capability(req: ExtractedRequirement) -> bool:
    return (accepted(req) and req.category.value in {"feature", "deliverable", "responsibility"}
            and req.polarity != "negative" and req.modality not in {"prohibited", "preferred", "optional", "conditional", "undecided"})


def eligible_task(req: ExtractedRequirement) -> bool:
    return (accepted(req) and req.polarity != "negative"
            and req.modality not in {"prohibited", "optional", "undecided"})
