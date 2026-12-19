"""Render a clean project brief from the requirement ledger."""

from app.analysis.ledger import RequirementLedger


def render_brief(ledger: RequirementLedger) -> str:
    def confirmed_for_scope(item) -> bool:
        return item.status == "confirmed" and item.verification.state not in {"unsupported", "contradicted"}

    lines = [f"# {ledger.title or 'Project brief'}"]
    if ledger.objective:
        lines += ["", "## Project overview", "", ledger.objective]

    groups = [
        ("Functional requirements", lambda r: confirmed_for_scope(r) and r.category in {"feature", "deliverable", "responsibility"} and r.polarity == "positive" and r.modality not in {"preferred", "optional", "conditional"}),
        ("Conditional requirements", lambda r: confirmed_for_scope(r) and r.polarity == "positive" and r.modality == "conditional"),
        ("Non-functional requirements", lambda r: confirmed_for_scope(r) and r.category == "other" and r.polarity == "positive"),
        ("Explicit exclusions", lambda r: confirmed_for_scope(r) and (r.polarity == "negative" or r.modality == "prohibited")),
        ("Budget and timeline constraints", lambda r: confirmed_for_scope(r) and r.category in {"constraint", "deadline"} and r.modality != "preferred"),
        ("Preferences", lambda r: confirmed_for_scope(r) and r.modality == "preferred"),
        ("Optional features", lambda r: confirmed_for_scope(r) and r.polarity == "positive" and r.modality == "optional"),
        ("Pending decisions", lambda r: r.status in {"unclear", "missing"} and r.gap_origin != "inferred"
         and r.verification.state not in {"unsupported", "contradicted"}),
    ]
    for heading, predicate in groups:
        items = [r for r in ledger.requirements if predicate(r)]
        if not items:
            continue
        lines += ["", f"## {heading}", ""]
        for item in items:
            suffix = " (conditional)" if item.modality == "conditional" else " (optional)" if item.modality == "optional" else ""
            lines.append(f"- {item.statement}{suffix}")
    return "\n".join(lines).rstrip() + "\n"
