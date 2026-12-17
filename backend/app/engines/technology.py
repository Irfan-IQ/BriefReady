"""Technology stack recommendation engine.

Rule-based catalogue → candidate stacks matched to confirmed requirements →
weighted MCDA ranking. Gemini-assisted candidates can be merged in but are
validated and deduplicated the same way as rule-based ones.

Only software projects receive stack recommendations. Scoring uses a documented
rubric where each component contributes 0.0–1.0 per criterion; these are
estimates, not benchmarks.
"""

from dataclasses import dataclass, field
import re

from app.engines.contracts import (
    TechnologyRecommendationInput,
    TechnologyRecommendationResult,
    TechnologyWeights,
)
from app.schemas import (
    ExtractedRequirement, RequirementStatus, TechnologyComponent,
    TechnologyStackCandidate,
)
from app.analysis.scope import accepted
from app.analysis.scope import mandatory_capability


CRITERIA = ("dev_speed", "deployment_simplicity", "scalability", "cost_efficiency", "maintainability", "team_familiarity")


@dataclass(frozen=True)
class Technology:
    name: str
    role: str
    description: str
    feature_tags: tuple[str, ...]
    project_categories: tuple[str, ...]
    incompatible_with: tuple[str, ...]
    scores: dict[str, float]


@dataclass(frozen=True)
class _StackRecipe:
    name: str
    components: tuple[str, ...]
    requires_tags: tuple[str, ...] = ()
    advantages: tuple[str, ...] = ()
    tradeoffs: tuple[str, ...] = ()


# Scores: each 0..1. "team_familiarity" is a placeholder (default 0.5) overridden
# per-request by caller-supplied values.
CATALOGUE: dict[str, Technology] = {
    "React": Technology("React", "frontend", "Component UI library for SPAs.",
        feature_tags=("web", "spa", "frontend"), project_categories=("web",), incompatible_with=(),
        scores={"dev_speed": 0.8, "deployment_simplicity": 0.7, "scalability": 0.8, "cost_efficiency": 0.8, "maintainability": 0.8, "team_familiarity": 0.5}),
    "Next.js": Technology("Next.js", "frontend", "React framework with SSR and static export.",
        feature_tags=("web", "ssr", "seo", "frontend"), project_categories=("web",), incompatible_with=(),
        scores={"dev_speed": 0.85, "deployment_simplicity": 0.85, "scalability": 0.85, "cost_efficiency": 0.75, "maintainability": 0.8, "team_familiarity": 0.5}),
    "Vue": Technology("Vue", "frontend", "Progressive UI framework.",
        feature_tags=("web", "spa", "frontend"), project_categories=("web",), incompatible_with=(),
        scores={"dev_speed": 0.8, "deployment_simplicity": 0.7, "scalability": 0.75, "cost_efficiency": 0.8, "maintainability": 0.8, "team_familiarity": 0.5}),
    "FastAPI": Technology("FastAPI", "backend", "Python async web framework with Pydantic schemas.",
        feature_tags=("api", "backend", "python", "ai"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.85, "deployment_simplicity": 0.75, "scalability": 0.8, "cost_efficiency": 0.85, "maintainability": 0.85, "team_familiarity": 0.5}),
    "Node.js (Express)": Technology("Node.js (Express)", "backend", "JavaScript/TypeScript backend.",
        feature_tags=("api", "backend", "realtime"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.8, "deployment_simplicity": 0.75, "scalability": 0.75, "cost_efficiency": 0.8, "maintainability": 0.75, "team_familiarity": 0.5}),
    "Django": Technology("Django", "backend", "Batteries-included Python framework.",
        feature_tags=("api", "backend", "admin", "auth"), project_categories=("web",), incompatible_with=(),
        scores={"dev_speed": 0.75, "deployment_simplicity": 0.7, "scalability": 0.75, "cost_efficiency": 0.8, "maintainability": 0.8, "team_familiarity": 0.5}),
    "PostgreSQL": Technology("PostgreSQL", "database", "Open-source relational database.",
        feature_tags=("database", "sql", "relational"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.75, "deployment_simplicity": 0.7, "scalability": 0.85, "cost_efficiency": 0.85, "maintainability": 0.85, "team_familiarity": 0.5}),
    "SQLite": Technology("SQLite", "database", "Single-file embedded database.",
        feature_tags=("database", "sql", "lightweight"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.95, "deployment_simplicity": 0.95, "scalability": 0.3, "cost_efficiency": 1.0, "maintainability": 0.7, "team_familiarity": 0.5}),
    "MongoDB": Technology("MongoDB", "database", "Document database.",
        feature_tags=("database", "nosql", "document"), project_categories=("web",), incompatible_with=(),
        scores={"dev_speed": 0.8, "deployment_simplicity": 0.7, "scalability": 0.85, "cost_efficiency": 0.7, "maintainability": 0.7, "team_familiarity": 0.5}),
    "Auth0": Technology("Auth0", "auth", "Hosted identity and authentication.",
        feature_tags=("auth", "login", "sso"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.9, "deployment_simplicity": 0.95, "scalability": 0.9, "cost_efficiency": 0.4, "maintainability": 0.85, "team_familiarity": 0.5}),
    "Supabase Auth": Technology("Supabase Auth", "auth", "Open-source auth bundled with Supabase.",
        feature_tags=("auth", "login", "sso"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.9, "deployment_simplicity": 0.9, "scalability": 0.8, "cost_efficiency": 0.85, "maintainability": 0.8, "team_familiarity": 0.5}),
    "Vercel": Technology("Vercel", "deployment", "Managed hosting for Next.js and static sites.",
        feature_tags=("deployment", "serverless"), project_categories=("web",), incompatible_with=(),
        scores={"dev_speed": 0.95, "deployment_simplicity": 0.95, "scalability": 0.85, "cost_efficiency": 0.65, "maintainability": 0.9, "team_familiarity": 0.5}),
    "Fly.io": Technology("Fly.io", "deployment", "Container hosting with global edges.",
        feature_tags=("deployment", "docker"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.75, "deployment_simplicity": 0.75, "scalability": 0.85, "cost_efficiency": 0.8, "maintainability": 0.8, "team_familiarity": 0.5}),
    "AWS (ECS)": Technology("AWS (ECS)", "deployment", "Container orchestration on AWS.",
        feature_tags=("deployment", "docker", "enterprise"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.5, "deployment_simplicity": 0.5, "scalability": 0.95, "cost_efficiency": 0.6, "maintainability": 0.7, "team_familiarity": 0.5}),
    "Socket.IO": Technology("Socket.IO", "realtime", "WebSocket library for Node.js.",
        feature_tags=("realtime", "chat", "websocket"), project_categories=("web",), incompatible_with=(),
        scores={"dev_speed": 0.85, "deployment_simplicity": 0.75, "scalability": 0.75, "cost_efficiency": 0.8, "maintainability": 0.75, "team_familiarity": 0.5}),
    "S3": Technology("S3", "storage", "Object storage.",
        feature_tags=("storage", "files", "uploads"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.9, "deployment_simplicity": 0.85, "scalability": 0.95, "cost_efficiency": 0.85, "maintainability": 0.9, "team_familiarity": 0.5}),
    "Gemini API": Technology("Gemini API", "ai", "Hosted LLM.",
        feature_tags=("ai", "llm", "analysis"), project_categories=("web", "api"), incompatible_with=(),
        scores={"dev_speed": 0.85, "deployment_simplicity": 0.9, "scalability": 0.9, "cost_efficiency": 0.55, "maintainability": 0.8, "team_familiarity": 0.5}),
    "Expo (React Native)": Technology("Expo (React Native)", "mobile", "Managed React Native toolchain for iOS/Android.",
        feature_tags=("mobile", "ios", "android", "frontend"), project_categories=("mobile",), incompatible_with=(),
        scores={"dev_speed": 0.85, "deployment_simplicity": 0.8, "scalability": 0.75, "cost_efficiency": 0.8, "maintainability": 0.8, "team_familiarity": 0.5}),
    "Flutter": Technology("Flutter", "mobile", "Dart-based cross-platform UI toolkit.",
        feature_tags=("mobile", "ios", "android", "frontend"), project_categories=("mobile",), incompatible_with=(),
        scores={"dev_speed": 0.8, "deployment_simplicity": 0.75, "scalability": 0.8, "cost_efficiency": 0.8, "maintainability": 0.8, "team_familiarity": 0.5}),
    "Supabase": Technology("Supabase", "backend", "Open-source Firebase alternative with Postgres, auth, storage.",
        feature_tags=("backend", "api", "auth", "database", "storage"), project_categories=("web", "mobile"), incompatible_with=(),
        scores={"dev_speed": 0.9, "deployment_simplicity": 0.9, "scalability": 0.8, "cost_efficiency": 0.8, "maintainability": 0.8, "team_familiarity": 0.5}),
    "Airflow": Technology("Airflow", "orchestration", "Workflow orchestration for data pipelines.",
        feature_tags=("data", "pipeline", "etl", "orchestration"), project_categories=("data",), incompatible_with=(),
        scores={"dev_speed": 0.7, "deployment_simplicity": 0.5, "scalability": 0.9, "cost_efficiency": 0.7, "maintainability": 0.75, "team_familiarity": 0.5}),
    "dbt": Technology("dbt", "transformation", "SQL-first data transformation.",
        feature_tags=("data", "sql", "transform", "analytics"), project_categories=("data",), incompatible_with=(),
        scores={"dev_speed": 0.85, "deployment_simplicity": 0.85, "scalability": 0.85, "cost_efficiency": 0.8, "maintainability": 0.9, "team_familiarity": 0.5}),
    "BigQuery": Technology("BigQuery", "warehouse", "Managed analytical warehouse.",
        feature_tags=("data", "warehouse", "analytics", "sql"), project_categories=("data",), incompatible_with=(),
        scores={"dev_speed": 0.85, "deployment_simplicity": 0.9, "scalability": 0.95, "cost_efficiency": 0.7, "maintainability": 0.85, "team_familiarity": 0.5}),
    "Retool": Technology("Retool", "internal_tool", "Low-code platform for internal admin tools.",
        feature_tags=("internal", "admin", "dashboard", "low-code"), project_categories=("internal",), incompatible_with=(),
        scores={"dev_speed": 0.95, "deployment_simplicity": 0.95, "scalability": 0.7, "cost_efficiency": 0.55, "maintainability": 0.8, "team_familiarity": 0.5}),
    "Appsmith": Technology("Appsmith", "internal_tool", "Open-source low-code internal tool builder.",
        feature_tags=("internal", "admin", "dashboard", "low-code"), project_categories=("internal",), incompatible_with=(),
        scores={"dev_speed": 0.9, "deployment_simplicity": 0.85, "scalability": 0.7, "cost_efficiency": 0.85, "maintainability": 0.75, "team_familiarity": 0.5}),
}


RECIPES: tuple[_StackRecipe, ...] = (
    _StackRecipe(
        "React + FastAPI + PostgreSQL on Vercel/Fly.io",
        ("React", "FastAPI", "PostgreSQL", "Vercel", "Fly.io"),
        requires_tags=("web",),
        advantages=("Fast iteration", "Strong typing end-to-end", "Open-source database"),
        tradeoffs=("Two hosting platforms to manage",),
    ),
    _StackRecipe(
        "Next.js + Node.js + MongoDB",
        ("Next.js", "Node.js (Express)", "MongoDB", "Vercel"),
        requires_tags=("web",),
        advantages=("Single language", "SSR + SEO out of the box"),
        tradeoffs=("Document model may not fit relational workloads",),
    ),
    _StackRecipe(
        "Django + PostgreSQL",
        ("Django", "PostgreSQL", "Fly.io"),
        requires_tags=("web",),
        advantages=("Built-in admin", "Battle-tested"),
        tradeoffs=("Slower frontend iteration than React/Next.js",),
    ),
    _StackRecipe(
        "React + FastAPI + SQLite (MVP)",
        ("React", "FastAPI", "SQLite"),
        requires_tags=("web",),
        advantages=("Minimal infrastructure", "Cheapest to run"),
        tradeoffs=("SQLite does not scale horizontally",),
    ),
    _StackRecipe(
        "Expo (React Native) + Supabase",
        ("Expo (React Native)", "Supabase"),
        requires_tags=("mobile",),
        advantages=("Single codebase for iOS + Android", "Hosted auth and database"),
        tradeoffs=("Vendor lock-in on Supabase",),
    ),
    _StackRecipe(
        "Flutter + Supabase",
        ("Flutter", "Supabase"),
        requires_tags=("mobile",),
        advantages=("Native-feel UI from Dart", "Hosted backend"),
        tradeoffs=("Separate Dart skillset from the web team",),
    ),
    _StackRecipe(
        "Airflow + dbt + BigQuery",
        ("Airflow", "dbt", "BigQuery"),
        requires_tags=("data",),
        advantages=("Analyst-friendly SQL transforms", "Warehouse-scale compute"),
        tradeoffs=("Airflow deployment and permissions have overhead",),
    ),
    _StackRecipe(
        "Retool admin",
        ("Retool", "PostgreSQL"),
        requires_tags=("internal",),
        advantages=("Ships an internal tool in days", "Role-based access out of the box"),
        tradeoffs=("Paid per-user pricing above the free tier",),
    ),
    _StackRecipe(
        "Appsmith admin",
        ("Appsmith", "PostgreSQL"),
        requires_tags=("internal",),
        advantages=("Self-hostable internal tooling", "Open-source"),
        tradeoffs=("Smaller ecosystem than Retool",),
    ),
    _StackRecipe(
        "React + FastAPI + PostgreSQL + Auth0",
        ("React", "FastAPI", "PostgreSQL", "Auth0", "Vercel", "Fly.io"),
        requires_tags=("web", "auth"),
        advantages=("Explicit account service", "Relational storage"),
        tradeoffs=("Hosted identity service has recurring costs",),
    ),
    _StackRecipe(
        "Next.js + Node.js + MongoDB + Auth0 + Socket.IO",
        ("Next.js", "Node.js (Express)", "MongoDB", "Auth0", "Socket.IO", "Vercel"),
        requires_tags=("web", "auth", "realtime"),
        advantages=("Account service", "Real-time updates"),
        tradeoffs=("Socket.IO requires a suitable persistent server deployment",),
    ),
    _StackRecipe(
        "React + FastAPI + PostgreSQL + Auth0 + Socket.IO",
        ("React", "FastAPI", "PostgreSQL", "Auth0", "Socket.IO", "Fly.io"),
        requires_tags=("web", "auth", "realtime"),
        advantages=("Account service", "Real-time updates"),
        tradeoffs=("Socket.IO also requires a compatible real-time server",),
    ),
)


@dataclass
class _Scored:
    candidate: TechnologyStackCandidate
    total: float
    criterion_scores: dict[str, float]
    key: str = field(default="")


def _detect_tags(requirements: list[ExtractedRequirement], semantic_tags: dict[str, list[str]] | None = None) -> set[str]:
    tags: set[str] = set()
    text = " ".join(req.statement.casefold() for req in requirements
                    if accepted(req) and req.polarity != "negative" and req.modality not in {"prohibited", "undecided"})
    if re.search(r"\b(?:mobile|ios|android|app store|play store)\b", text):
        tags.add("mobile")
    if re.search(r"\b(?:pipeline|etl|data warehouse|analytics|transform(?:ation)?)\b", text):
        tags.add("data")
    if re.search(r"\b(?:internal tool|admin panel|back office|crm)\b", text):
        tags.add("internal")
    if re.search(r"\b(?:login|log in|sign in|accounts?|auth(?:entication)?)\b", text):
        tags.add("auth")
    if re.search(r"\b(?:chat|real[ -]?time|websockets?|live updates?)\b", text):
        tags.add("realtime")
    if re.search(r"\b(?:upload(?:s|ed)?|files?|image gallery|photos?)\b", text):
        tags.add("storage")
    if re.search(r"\b(?:ai|gemini|llm|assistant)\b", text):
        tags.add("ai")
    if re.search(r"\b(?:ecommerce|payments?|checkout|orders?)\b", text):
        tags.add("database")
    for req in requirements:
        if accepted(req) and req.polarity != "negative" and req.modality not in {"prohibited", "undecided"}:
            tags.update((semantic_tags or {}).get(req.id, []))
    if not tags & {"mobile", "data", "internal"}:
        tags.add("web")
    return tags


def _stack_key(components: list[TechnologyComponent]) -> str:
    return "|".join(sorted(component.name for component in components))


def _components_from_recipe(recipe: _StackRecipe) -> list[TechnologyComponent]:
    components: list[TechnologyComponent] = []
    for name in recipe.components:
        tech = CATALOGUE.get(name)
        if tech is None:
            continue
        components.append(TechnologyComponent(role=tech.role, name=tech.name, description=tech.description))
    return components


def generate_rule_candidates(input_: TechnologyRecommendationInput) -> list[TechnologyStackCandidate]:
    if input_.project_type != "software":
        return []
    tags = _detect_tags(input_.requirements, input_.semantic_tags)
    hard_tags = _detect_tags([req for req in input_.requirements if mandatory_capability(req)], input_.semantic_tags)
    candidates: list[TechnologyStackCandidate] = []
    requirement_ids = [req.id for req in input_.requirements if accepted(req) and req.polarity != "negative"]
    for index, recipe in enumerate(RECIPES, 1):
        if not set(recipe.requires_tags) <= tags:
            continue
        components = _components_from_recipe(recipe)
        component_names = {component.name for component in components}
        additions = {"auth": "Auth0", "storage": "S3", "ai": "Gemini API"}
        if "realtime" in hard_tags and "Node.js (Express)" in component_names:
            additions["realtime"] = "Socket.IO"
        for tag, name in additions.items():
            if tag in hard_tags and name not in component_names and not any(component.role == tag for component in components):
                tech = CATALOGUE[name]
                components.append(TechnologyComponent(role=tech.role, name=tech.name, description=tech.description))
                component_names.add(name)
        if not components:
            continue
        candidates.append(TechnologyStackCandidate(
            id=f"s{index}",
            name=recipe.name,
            rationale=f"Recommendation for accepted requirement IDs: {', '.join(requirement_ids) or 'none'}; project capabilities: {', '.join(sorted(tags))}.",
            components=components,
            advantages=list(recipe.advantages),
            tradeoffs=list(recipe.tradeoffs),
            requirement_ids=requirement_ids,
            source="rule",
        ))
    return candidates


def _validate_candidates(
    candidates: list[TechnologyStackCandidate],
) -> tuple[list[TechnologyStackCandidate], list[str]]:
    seen: dict[str, TechnologyStackCandidate] = {}
    warnings: list[str] = []
    cleaned: list[TechnologyStackCandidate] = []
    for candidate in candidates:
        key = _stack_key(candidate.components)
        if not key:
            warnings.append(f"Skipped {candidate.name!r}: no known components")
            continue
        if key in seen:
            warnings.append(f"Skipped duplicate stack {candidate.name!r}")
            continue
        incompatible: list[str] = []
        names = [component.name for component in candidate.components]
        for component in candidate.components:
            tech = CATALOGUE.get(component.name)
            if tech is None:
                continue
            for other in tech.incompatible_with:
                if other in names:
                    incompatible.append(f"{component.name} is incompatible with {other}")
        updated = candidate.model_copy(update={
            "compatibility_warnings": candidate.compatibility_warnings + incompatible,
        })
        if incompatible:
            warnings.extend(incompatible)
        seen[key] = updated
        cleaned.append(updated)
    return cleaned, warnings


def _score(candidate: TechnologyStackCandidate, weights: dict[str, float], familiarity: dict[str, float]) -> tuple[float, dict[str, float]]:
    criterion_scores: dict[str, float] = {}
    for name in CRITERIA:
        component_values: list[float] = []
        for component in candidate.components:
            tech = CATALOGUE.get(component.name)
            if tech is None:
                continue
            value = tech.scores.get(name, 0.5)
            if name == "team_familiarity" and component.name in familiarity:
                value = familiarity[component.name]
            component_values.append(value)
        average = sum(component_values) / len(component_values) if component_values else 0.0
        criterion_scores[name] = round(average, 4)
    total = sum(criterion_scores[name] * weights[name] for name in CRITERIA)
    return round(total * 100, 2), criterion_scores


def _alternatives_for(candidate: TechnologyStackCandidate, ranked_names: list[str]) -> list[str]:
    roles = {component.role for component in candidate.components}
    return [name for name in ranked_names if name != candidate.name][:2] if roles else []


def rank_candidates(input_: TechnologyRecommendationInput) -> TechnologyRecommendationResult:
    """Deterministic MCDA ranking; no Gemini call."""
    warnings: list[str] = []
    if input_.project_type != "software":
        warnings.append("Technology recommendations are only generated for software projects.")
        return TechnologyRecommendationResult(ranked_candidates=[], warnings=warnings)

    combined = list(input_.rule_candidates) + list(input_.gemini_candidates)
    if not combined:
        combined = generate_rule_candidates(input_)
    validated, validation_warnings = _validate_candidates(combined)
    warnings.extend(validation_warnings)
    hard_tags = _detect_tags([req for req in input_.requirements if mandatory_capability(req)], input_.semantic_tags)
    required_roles = hard_tags & {"auth", "realtime", "storage", "ai", "mobile", "internal", "data"}
    role_for = {"internal": "internal_tool", "data": "warehouse"}
    if required_roles:
        compliant = [candidate for candidate in validated if all(
            (role_for.get(tag, tag) in {component.role for component in candidate.components})
            for tag in required_roles)]
        if not compliant:
            warnings.append("No candidate satisfies all mandatory capability roles; technology selection needs review.")
        validated = compliant
    exclusions = " ".join(req.statement.casefold() for req in input_.requirements
                          if accepted(req) and (req.polarity == "negative" or req.modality == "prohibited"))
    if exclusions and any(word in exclusions for word in ("account", "login", "sign in", "authentication")):
        without_auth = [candidate for candidate in validated
                        if all(component.role != "auth" for component in candidate.components)]
        if len(without_auth) != len(validated):
            warnings.append("Stacks with explicit authentication components were excluded by client scope.")
        validated = without_auth
    if not validated:
        return TechnologyRecommendationResult(ranked_candidates=[], warnings=warnings)

    raw_weights = input_.weights.model_dump()
    total = sum(raw_weights.values())
    if not input_.team_familiarity:
        raw_weights["team_familiarity"] = 0.0
        total = sum(raw_weights.values())
    weights = {name: raw_weights[name] / total for name in CRITERIA}

    scored: list[_Scored] = []
    for candidate in validated:
        score, criterion_scores = _score(candidate, weights, input_.team_familiarity)
        updated = candidate.model_copy(update={
            "score": score, "criterion_scores": criterion_scores,
        })
        scored.append(_Scored(candidate=updated, total=score, criterion_scores=criterion_scores, key=updated.name))
    scored.sort(key=lambda item: (-item.total, item.candidate.source == "gemini", item.key))
    ranked_names = [item.candidate.name for item in scored]
    final: list[TechnologyStackCandidate] = []
    for item in scored:
        alternatives = [name for name in ranked_names if name != item.candidate.name][:2]
        final.append(item.candidate.model_copy(update={"alternatives": alternatives}))
    if len({round(item.total, 2) for item in scored}) == 1 and len(scored) > 1:
        warnings.append("All candidates scored identically with the current weights.")
    return TechnologyRecommendationResult(ranked_candidates=final, warnings=warnings)


def rerank_candidates(
    existing: list[TechnologyStackCandidate],
    weights: TechnologyWeights,
    team_familiarity: dict[str, float] | None = None,
) -> TechnologyRecommendationResult:
    """Rerank previously generated candidates with a new weight vector."""
    return rank_candidates(TechnologyRecommendationInput(
        project_type="software", requirements=[], rule_candidates=existing,
        weights=weights, team_familiarity=team_familiarity or {},
    ))
