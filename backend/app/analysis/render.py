"""Presentation only: no inferred commitments."""

from app.analysis.ledger import RequirementLedger


def render_brief(ledger: RequirementLedger) -> str:
    def confirmed_for_scope(item) -> bool:
        return item.status == "confirmed" and item.verification.state == "supported"

    lines = [f"# {ledger.title or 'Project brief'}"]
    if ledger.objective:
        lines += ["", "## Project overview", "", "Generated summary; confirm against the source:",
                  ledger.objective]

    groups = [
        ("Functional requirements", lambda r: confirmed_for_scope(r) and r.category in {"feature", "deliverable", "responsibility"} and r.polarity == "positive" and r.modality not in {"preferred", "optional", "conditional"}),
        ("Conditional requirements", lambda r: confirmed_for_scope(r) and r.polarity == "positive" and r.modality == "conditional"),
        ("Non-functional requirements", lambda r: confirmed_for_scope(r) and r.category == "other" and r.polarity == "positive"),
        ("Explicit exclusions", lambda r: confirmed_for_scope(r) and (r.polarity == "negative" or r.modality == "prohibited")),
        ("Budget and timeline constraints", lambda r: confirmed_for_scope(r) and r.category in {"constraint", "deadline"} and r.modality != "preferred"),
        ("Preferences", lambda r: confirmed_for_scope(r) and r.modality == "preferred"),
        ("Unclear requirements", lambda r: r.status == "unclear"),
        ("Missing decisions", lambda r: r.status == "missing"),
        ("Claims requiring review", lambda r: r.status == "confirmed" and r.verification.state != "supported"),
    ]
    for heading, predicate in groups:
        items = [r for r in ledger.requirements if predicate(r)]
        if not items:
            continue
        lines += ["", f"## {heading}", ""]
        for item in items:
            prefix = "Suggested clarification: " if item.status == "missing" and item.gap_origin == "inferred" else ""
            suffix = " (conditional)" if item.modality == "conditional" else " (optional)" if item.modality == "optional" else ""
            if item.verification.state in {"contradicted", "unsupported"}:
                suffix += f" ({item.verification.state}; review evidence)"
            elif item.verification.state == "uncertain":
                suffix += " (verification incomplete)"
            lines.append(f"- {prefix}{item.statement}{suffix}")
    if ledger.questions:
        lines += ["", "## Clarification questions", ""]
        lines += [f"- {q.question}" for q in ledger.questions]
    return "\n".join(lines).rstrip() + "\n"
