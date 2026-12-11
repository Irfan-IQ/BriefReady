from app.analysis.models import Finding, NormalizedInput
from app.schemas import SourceEvidence


def validate_evidence(finding: Finding, source: NormalizedInput) -> SourceEvidence | None:
    """Locate an exact quote in the original text; reject invented quotations."""
    if finding.start is not None or finding.end is not None:
        if finding.start is None or finding.end is None:
            return None
        start = finding.start
        if source.source_text[start:finding.end] != finding.evidence_quote:
            return None
    else:
        start = source.source_text.find(finding.evidence_quote)
    if start < 0:
        return None
    return SourceEvidence(
        source_id=source.source_id,
        quote=finding.evidence_quote,
        start=start,
        end=start + len(finding.evidence_quote),
    )
