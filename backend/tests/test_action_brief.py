from fastapi.testclient import TestClient

from app.engines.action_brief import extract_candidate_tasks, generate_action_brief
from app.engines.contracts import ActionBriefInput
from app.main import app
from app.schemas import ActionTask, ExtractedRequirement, RequirementCategory, RequirementStatus, SourceEvidence


def _confirmed(id: str, category: RequirementCategory, statement: str) -> ExtractedRequirement:
    return ExtractedRequirement(
        id=id, category=category, statement=statement, status=RequirementStatus.CONFIRMED,
        confidence=0.9, evidence=[SourceEvidence(source_id="client_request", quote=statement[:10], start=0, end=min(10, len(statement)))],
    )


def _task(id: str, title: str = "T", depends_on: list[str] | None = None, priority: int = 2) -> ActionTask:
    return ActionTask(
        id=id, title=title, description="", priority=priority, depends_on=depends_on or [],
        requirement_ids=[], category="build", blocking_clarification_ids=[], explanation="",
    )


def test_linear_graph_orders_tasks_by_dependency_chain() -> None:
    tasks = [_task("t3", depends_on=["t2"]), _task("t2", depends_on=["t1"]), _task("t1")]
    result = generate_action_brief(ActionBriefInput(candidate_tasks=tasks))
    assert [task.id for task in result.ordered_tasks] == ["t1", "t2", "t3"]
    assert result.cycle_task_ids == []
    assert result.dependency_levels == [["t1"], ["t2"], ["t3"]]


def test_branching_graph_produces_parallel_groups() -> None:
    tasks = [
        _task("design"), _task("build_a", depends_on=["design"]),
        _task("build_b", depends_on=["design"]), _task("ship", depends_on=["build_a", "build_b"]),
    ]
    result = generate_action_brief(ActionBriefInput(candidate_tasks=tasks))
    middle_level = next(level for level in result.dependency_levels if "build_a" in level)
    assert "build_b" in middle_level
    assert any(len(group) >= 2 for group in result.parallel_groups)
    assert result.ordered_tasks[0].id == "design"
    assert result.ordered_tasks[-1].id == "ship"


def test_disconnected_components_are_ordered_deterministically() -> None:
    tasks = [_task("a1"), _task("a2", depends_on=["a1"]), _task("b1"), _task("b2", depends_on=["b1"])]
    result = generate_action_brief(ActionBriefInput(candidate_tasks=tasks))
    order = [task.id for task in result.ordered_tasks]
    assert order.index("a1") < order.index("a2")
    assert order.index("b1") < order.index("b2")
    assert result.cycle_task_ids == []


def test_cycle_is_detected_and_not_hidden() -> None:
    tasks = [_task("t1", depends_on=["t2"]), _task("t2", depends_on=["t1"])]
    result = generate_action_brief(ActionBriefInput(candidate_tasks=tasks))
    assert set(result.cycle_task_ids) == {"t1", "t2"}
    assert all(blocked.reason for blocked in result.blocked_tasks)
    assert {blocked.task.id for blocked in result.blocked_tasks} == {"t1", "t2"}


def test_unknown_dependency_is_removed_and_reported() -> None:
    tasks = [_task("t1", depends_on=["ghost"]), _task("t2", depends_on=["t1", "t1"])]
    result = generate_action_brief(ActionBriefInput(candidate_tasks=tasks))
    errors = " ".join(result.validation_errors)
    assert "unknown dependency ghost" in errors
    assert "duplicate dependency t1" in errors
    assert [task.id for task in result.ordered_tasks] == ["t1", "t2"]


def test_self_dependency_is_stripped() -> None:
    tasks = [_task("t1", depends_on=["t1"])]
    result = generate_action_brief(ActionBriefInput(candidate_tasks=tasks))
    assert any("self-dependency" in error for error in result.validation_errors)
    assert result.ordered_tasks[0].depends_on == []
    assert result.cycle_task_ids == []


def test_blocked_task_propagates_to_dependents() -> None:
    tasks = [
        ActionTask(
            id="t1", title="Confirm scope", description="", priority=1,
            depends_on=[], requirement_ids=["r1"], category="discovery",
            blocking_clarification_ids=["q1"], explanation="",
        ),
        _task("t2", depends_on=["t1"]),
    ]
    result = generate_action_brief(ActionBriefInput(candidate_tasks=tasks))
    blocked_ids = {entry.task.id for entry in result.blocked_tasks}
    assert blocked_ids == {"t1", "t2"}
    t2 = next(entry for entry in result.blocked_tasks if entry.task.id == "t2")
    assert t2.blocking_task_ids == ["t1"]


def test_rule_based_task_extraction_from_confirmed_requirements() -> None:
    requirements = [
        _confirmed("r1", RequirementCategory.DELIVERABLE, "Build a website with 5 pages"),
        _confirmed("r2", RequirementCategory.FEATURE, "Online ordering with payment"),
        _confirmed("r3", RequirementCategory.DEADLINE, "Launch by March 15, 2027"),
    ]
    tasks = extract_candidate_tasks(requirements)
    titles = [task.title for task in tasks]
    assert "Confirm scope and deliverables" in titles
    assert "Build core pages" in titles
    assert "Integrate online ordering and payment" in titles
    assert "Prepare launch and handover" in titles
    build = next(task for task in tasks if task.title == "Build core pages")
    assert build.depends_on


def test_action_brief_endpoint_returns_nodes_and_edges() -> None:
    client = TestClient(app)
    response = client.post("/api/v1/action-brief", json={
        "candidate_tasks": [
            {"id": "t1", "title": "A", "description": "", "priority": 1, "depends_on": [],
             "requirement_ids": [], "category": "discovery", "blocking_clarification_ids": [], "explanation": ""},
            {"id": "t2", "title": "B", "description": "", "priority": 2, "depends_on": ["t1"],
             "requirement_ids": [], "category": "build", "blocking_clarification_ids": [], "explanation": ""},
        ],
    })
    assert response.status_code == 200
    body = response.json()
    assert len(body["nodes"]) == 2
    assert body["edges"] == [{"source": "t1", "target": "t2"}]
    assert [task["id"] for task in body["ordered_tasks"]] == ["t1", "t2"]
