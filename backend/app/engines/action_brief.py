"""Actionable brief engine: task extraction, dependency validation, Kahn's sort.

Tasks are implementation recommendations, not confirmed client requirements.
Each task cites the confirmed requirements it addresses.
"""

from collections import defaultdict, deque
from dataclasses import dataclass

from app.engines.contracts import (
    ActionBriefInput, ActionBriefResult, BlockedTask, GraphEdge, GraphNode,
)
from app.schemas import ActionTask, ExtractedRequirement, RequirementCategory, RequirementStatus
from app.analysis.scope import eligible_task


@dataclass(frozen=True)
class _Template:
    title: str
    description: str
    category: str
    priority: int
    keywords: tuple[str, ...]
    depends_on_categories: tuple[str, ...] = ()


_TEMPLATES: tuple[_Template, ...] = (
    _Template(
        "Confirm scope and deliverables", "Collect every deliverable and scope boundary in writing.",
        "discovery", 1, ("deliverable", "scope"),
    ),
    _Template(
        "Confirm deadline and milestones", "Lock the delivery date and any intermediate milestones.",
        "discovery", 1, ("deadline", "milestone", "launch"), ("discovery",),
    ),
    _Template(
        "Design information architecture", "Draft the page list, navigation, and user flows.",
        "design", 2, ("page", "flow", "navigation"), ("discovery",),
    ),
    _Template(
        "Design visual style", "Produce the colour, typography, and layout decisions.",
        "design", 2, ("style", "visual", "brand"), ("discovery",),
    ),
    _Template(
        "Build core pages", "Implement the agreed pages with the confirmed content.",
        "build", 2, ("page", "website", "web site"), ("design",),
    ),
    _Template(
        "Integrate online ordering and payment", "Wire up the ordering flow and the payment provider.",
        "integration", 1, ("order", "payment", "checkout"), ("build",),
    ),
    _Template(
        "Integrate booking and reservations", "Implement the booking flow and cancellation rules.",
        "integration", 2, ("book", "reservation", "reserve"), ("build",),
    ),
    _Template(
        "Set up account and authentication", "Implement sign-up, sign-in, and account management.",
        "integration", 2, ("account", "login", "authentication", "sign in"), ("build",),
    ),
    _Template(
        "Test against acceptance criteria", "Verify functional, visual, and performance acceptance criteria.",
        "testing", 2, ("acceptance", "criteria", "quality"), ("build", "integration"),
    ),
    _Template(
        "Prepare launch and handover", "Deploy to production and hand over documentation and credentials.",
        "launch", 1, ("launch", "deploy", "go live", "handover"), ("testing",),
    ),
    _Template(
        "Manage inventory", "Implement inventory levels, restocking, and sold-out product handling.",
        "build", 2, ("inventory", "restock", "replenish", "sold-out"),
    ),
    _Template(
        "Track deliveries", "Show customers the status and location of their deliveries.",
        "build", 2, ("delivery tracking", "track deliveries", "shipment status"),
    ),
)

# Curated capability paraphrases are a conservative fallback when local semantic
# inference is unavailable. Each phrase maps to one decision, not a loose token.
_CAPABILITY_PHRASES = {
    "Integrate online ordering and payment": ("purchase products", "place orders", "buy products", "pay online"),
    "Integrate booking and reservations": ("schedule appointments", "reserve a slot", "book a time"),
    "Set up account and authentication": ("sign in", "log in", "google sign in", "create a profile"),
}


def _tokens(text: str) -> set[str]:
    import re
    return {word for word in re.findall(r"[a-z0-9]+", text.casefold()) if len(word) > 2}


def _matches(statement: str, keywords: tuple[str, ...]) -> bool:
    """Match a requirement to a template by keyword OR token overlap.

    Keyword substring match catches the direct case ("book a table" → book).
    Token overlap with the template keywords catches paraphrases where a
    morphological variant was used ("reservations" → "reserve"): both become
    content tokens after stripping common suffixes, so a single-token overlap
    is enough to flag the template.
    """
    lower = statement.casefold()
    if any(keyword in lower for keyword in keywords):
        return True
    statement_tokens = _tokens(statement)
    keyword_tokens: set[str] = set()
    for keyword in keywords:
        keyword_tokens.update(_tokens(keyword))
    if not keyword_tokens:
        return False
    stems = {token[:-1] if len(token) > 4 and token.endswith("s") else token for token in statement_tokens}
    keyword_stems = {token[:-1] if len(token) > 4 and token.endswith("s") else token for token in keyword_tokens}
    return bool(stems & keyword_stems)


def _matches_template(statement: str, template: _Template) -> bool:
    lower = statement.casefold()
    return (_matches(statement, template.keywords) or
            any(phrase in lower for phrase in _CAPABILITY_PHRASES.get(template.title, ())))


def extract_candidate_tasks(
    requirements: list[ExtractedRequirement],
    clarification_question_ids: list[str] | None = None,
    questions=None,
    semantic_matches: dict[str, list[str]] | None = None,
) -> list[ActionTask]:
    """Rule-based task extraction from confirmed requirements.

    Tasks are generated only from Confirmed requirements. Unclear or Missing
    requirements become `blocking_clarification_ids` on the task that would
    address them.
    """
    clarification_question_ids = clarification_question_ids or []
    confirmed = [req for req in requirements if eligible_task(req)]
    unresolved = [req for req in requirements if req.status != RequirementStatus.CONFIRMED]
    question_map = {req_id: [] for req_id in (req.id for req in requirements)}
    for question in questions or []:
        if question.blocking:
            for req_id in question.requirement_ids:
                question_map.setdefault(req_id, []).append(question.id)

    tasks: list[ActionTask] = []
    by_category: dict[str, list[str]] = defaultdict(list)
    for index, template in enumerate(_TEMPLATES, 1):
        matched = [req for req in confirmed if _matches_template(req.statement, template)
                   or template.title in (semantic_matches or {}).get(req.id, [])]
        blocking_reqs = [req for req in unresolved if _matches_template(req.statement, template)]
        if not matched and not blocking_reqs:
            # Keep "confirm scope" and "confirm deadline" as always-on recommendations.
            if template.category != "discovery":
                continue
        depends_on: list[str] = []
        for dep_category in template.depends_on_categories:
            depends_on.extend(by_category.get(dep_category, []))
        task_id = f"t{index}"
        title = template.title
        description = template.description
        if title == "Integrate online ordering and payment" and not any(
            word in req.statement.casefold() for req in matched for word in ("pay", "payment", "checkout")
        ):
            title = "Implement online ordering"
            description = "Implement the supported ordering flow; confirm payment handling separately."
        tasks.append(ActionTask(
            id=task_id,
            title=title,
            description=description,
            priority=template.priority,
            depends_on=depends_on,
            requirement_ids=[req.id for req in matched],
            category=template.category,
            conditional=bool(matched) and all(req.modality == "conditional" for req in matched),
            preference=bool(matched) and all(req.modality == "preferred" for req in matched),
            blocking_clarification_ids=list(dict.fromkeys(
                qid for req in [*matched, *blocking_reqs] for qid in question_map.get(req.id, [])
            )) if questions else (clarification_question_ids if blocking_reqs else []),
            explanation=(
                f"Recommended because {len(matched)} confirmed requirement(s) match this area"
                + (f" and {len(blocking_reqs)} requirement(s) need clarification" if blocking_reqs else "")
                + "."
            ),
        ))
        by_category[template.category].append(task_id)
    matched_ids = {req_id for task in tasks for req_id in task.requirement_ids}
    for req in confirmed:
        if req.id in matched_ids or req.category not in {RequirementCategory.FEATURE, RequirementCategory.DELIVERABLE,
                                                           RequirementCategory.RESPONSIBILITY}:
            continue
        tasks.append(ActionTask(
            id=f"requirement-{req.id}", title=f"Implement: {req.statement[:100]}",
            description="Plan and implement this accepted requirement; review the exact acceptance criteria.",
            priority=2, requirement_ids=[req.id], category="other",
            conditional=req.modality == "conditional",
            preference=req.modality == "preferred",
            blocking_clarification_ids=question_map.get(req.id, []),
            explanation="Generic task for an accepted requirement without a matching template.",
        ))
    return tasks


def _validate_graph(tasks: list[ActionTask]) -> tuple[list[ActionTask], list[str]]:
    errors: list[str] = []
    ids = {task.id for task in tasks}
    cleaned: list[ActionTask] = []
    for task in tasks:
        seen: set[str] = set()
        deps: list[str] = []
        for dep in task.depends_on:
            if dep == task.id:
                errors.append(f"{task.id}: self-dependency removed")
                continue
            if dep not in ids:
                errors.append(f"{task.id}: unknown dependency {dep} removed")
                continue
            if dep in seen:
                errors.append(f"{task.id}: duplicate dependency {dep} removed")
                continue
            seen.add(dep)
            deps.append(dep)
        cleaned.append(task.model_copy(update={"depends_on": deps}))
    return cleaned, errors


def _kahn(tasks: list[ActionTask]) -> tuple[list[str], list[list[str]], list[str]]:
    """Return topological order, dependency levels, and cycle member ids."""
    adjacency: dict[str, list[str]] = defaultdict(list)
    in_degree: dict[str, int] = {task.id: 0 for task in tasks}
    for task in tasks:
        for dep in task.depends_on:
            adjacency[dep].append(task.id)
            in_degree[task.id] += 1
    priority: dict[str, int] = {task.id: task.priority for task in tasks}
    input_order: dict[str, int] = {task.id: index for index, task in enumerate(tasks)}
    queue = deque(sorted((tid for tid, degree in in_degree.items() if degree == 0),
                         key=lambda tid: (priority[tid], input_order[tid])))
    order: list[str] = []
    levels: list[list[str]] = []
    while queue:
        level = sorted(queue, key=lambda tid: (priority[tid], input_order[tid]))
        queue.clear()
        levels.append(level)
        order.extend(level)
        next_candidates: list[str] = []
        for tid in level:
            for successor in adjacency[tid]:
                in_degree[successor] -= 1
                if in_degree[successor] == 0:
                    next_candidates.append(successor)
        queue.extend(sorted(next_candidates, key=lambda tid: (priority[tid], input_order[tid])))
    cycle_ids = [tid for tid, degree in in_degree.items() if degree > 0]
    return order, levels, cycle_ids


def generate_action_brief(input_: ActionBriefInput) -> ActionBriefResult:
    """Validate the dependency graph, run Kahn's, and build a frontend-ready result."""
    if input_.candidate_tasks:
        raw_tasks = list(input_.candidate_tasks)
    else:
        raw_tasks = extract_candidate_tasks(input_.requirements, input_.clarification_question_ids,
                                            input_.questions, input_.semantic_matches)
    if not raw_tasks:
        return ActionBriefResult()

    tasks, errors = _validate_graph(raw_tasks)
    order, levels, cycle_ids = _kahn(tasks)
    by_id = {task.id: task for task in tasks}
    ordered = [by_id[tid] for tid in order if tid in by_id]
    cycle_tasks_in_order = [by_id[tid] for tid in cycle_ids]
    ordered.extend(cycle_tasks_in_order)

    # Blocked status propagation: a task is blocked if it has blocking
    # clarifications/requirements or depends on a blocked task.
    unresolved_reqs = {
        req.id for req in input_.requirements
        if req.status != RequirementStatus.CONFIRMED
    }
    blocked_ids: set[str] = set()
    blocked_entries: dict[str, BlockedTask] = {}
    for tid in order + cycle_ids:
        task = by_id.get(tid)
        if task is None:
            continue
        own_block_reqs = [rid for rid in task.requirement_ids if rid in unresolved_reqs]
        own_block_clars = list(task.blocking_clarification_ids)
        upstream = [dep for dep in task.depends_on if dep in blocked_ids]
        if own_block_reqs or own_block_clars or upstream or tid in cycle_ids:
            reason_parts = []
            if own_block_reqs:
                reason_parts.append(f"{len(own_block_reqs)} unresolved requirement(s)")
            if own_block_clars:
                reason_parts.append(f"{len(own_block_clars)} clarification question(s)")
            if upstream:
                reason_parts.append(f"{len(upstream)} blocked upstream task(s)")
            if tid in cycle_ids:
                reason_parts.append("cyclic dependency")
            blocked_entries[tid] = BlockedTask(
                task=task,
                blocking_requirement_ids=own_block_reqs,
                blocking_clarification_ids=own_block_clars,
                blocking_task_ids=upstream,
                reason="; ".join(reason_parts) if reason_parts else "blocked",
            )
            blocked_ids.add(tid)

    nodes = [GraphNode(
        id=task.id, title=task.title,
        level=next((index for index, level in enumerate(levels) if task.id in level), len(levels)),
        category=task.category, blocked=task.id in blocked_ids,
    ) for task in tasks]
    edges = [GraphEdge(source=dep, target=task.id) for task in tasks for dep in task.depends_on]
    parallel_groups = [level for level in levels if len(level) > 1]
    tasks = [task.model_copy(update={"blocked": task.id in blocked_ids,
                                     "blocked_reason": blocked_entries[task.id].reason if task.id in blocked_entries else ""})
             for task in tasks]
    by_id = {task.id: task for task in tasks}
    ordered = [by_id[tid] for tid in order + cycle_ids if tid in by_id]
    blocked_entries = {tid: entry.model_copy(update={"task": by_id[tid]}) for tid, entry in blocked_entries.items()}

    return ActionBriefResult(
        tasks=tasks,
        ordered_tasks=ordered,
        nodes=nodes,
        edges=edges,
        dependency_levels=levels,
        parallel_groups=parallel_groups,
        blocked_tasks=list(blocked_entries.values()),
        cycle_task_ids=cycle_ids,
        validation_errors=errors,
    )
