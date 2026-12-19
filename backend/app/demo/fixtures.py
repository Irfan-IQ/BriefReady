"""Deterministic Pulse — Product Development Workspace fixtures for isolated demo sessions."""

from __future__ import annotations

from typing import Any

from app.analysis.project_ledger import ProjectRequirementRecord
from app.schemas import (
    ActionTask,
    AnalysisResponse,
    ClarificationQuestion,
    ClientInput,
    ExtractedRequirement,
    ExtractorResult,
    RequirementCategory,
    RequirementStatus,
    SourceEvidence,
    TechnologyComponent,
    TechnologyStackCandidate,
    VerificationReport,
)

DEMO_PROJECT_NAME = "Pulse — Product Development Workspace"
DEMO_CLIENT_NAME = "Pulse Technologies"
DEMO_PROJECT_DESCRIPTION = (
    "Pulse is a fictional SaaS scheduling platform for small businesses. "
    "Explore how BriefReady transforms evolving client conversations into "
    "evidence-backed requirements, briefs, tasks, stacks, and tracked versions."
)
DEMO_SHARED_CONTEXT = (
    "File: pulse-discovery-notes.md\n"
    "Product: Pulse SaaS scheduling platform for small businesses.\n"
    "Audience: Small business owners and their booking customers.\n"
    "Delivery: Phased launch — Release 1 focuses on core scheduling, owner dashboard, and email notifications.\n"
    "Browser targets: Modern mobile and desktop web browsers."
)
DEMO_CONTEXT_FILES = [{"name": "pulse-discovery-notes.md", "size": len(DEMO_SHARED_CONTEXT)}]

CONV1_TITLE = "Initial Product Requirements"
CONV1_TEXT = (
    "We are building Pulse, a SaaS scheduling platform for small businesses. "
    "We need a responsive web application where customers can register, create appointments, and manage their bookings. "
    "Business owners should have a dashboard to manage availability. "
    "We need email notifications and a modern landing page with pricing and a waitlist. "
    "The application should support mobile and desktop browsers. "
    "Our target launch is approximately six weeks from now."
)

CONV2_TITLE = "Booking and Payment Updates"
CONV2_TEXT = (
    "We have discussed the booking workflow internally. "
    "Customers should be able to cancel bookings up to 24 hours before the appointment. "
    "Business owners need to define their own cancellation policy. "
    "We also want customers to receive booking confirmation emails and reminders 24 hours before appointments.\n\n"
    "We now want to support online payments using a payment gateway. "
    "The system should support both free and paid bookings.\n\n"
    "We would also like Google Calendar synchronization, although it is not essential for the first release."
)

CONV3_TITLE = "Final Scope Adjustments"
CONV3_TEXT = (
    "After reviewing the development plan, we want the first release to focus on booking management, owner dashboards, and email notifications.\n\n"
    "Online payments are still important but can be introduced in the second release. "
    "Google Calendar synchronization should also move to a later phase.\n\n"
    "We need an administrative dashboard where our internal team can manage business accounts. "
    "We also need role-based access control.\n\n"
    "The launch date has been moved forward by one week, so please prioritize the core booking experience."
)


def _ev(text: str, quote: str, source_id: str = "client_request") -> list[SourceEvidence]:
    start = text.index(quote)
    return [SourceEvidence(source_id=source_id, quote=quote, start=start, end=start + len(quote))]


def _req(
    req_id: str,
    stable_id: str,
    category: RequirementCategory,
    statement: str,
    status: RequirementStatus,
    evidence: list[SourceEvidence],
    *,
    modality: str = "required",
    polarity: str = "positive",
    change_type: str | None = None,
    confidence: float = 0.92,
    ver_state: str = "supported",
) -> ExtractedRequirement:
    return ExtractedRequirement(
        id=req_id,
        stable_id=stable_id,
        change_type=change_type,
        category=category,
        statement=statement,
        status=status,
        confidence=confidence,
        evidence=evidence,
        modality=modality,
        polarity=polarity,
        verification={"state": ver_state, "method": "hybrid"} if status != RequirementStatus.MISSING else None,
    )


def _stacks(req_ids: list[str], *, include_payments: bool = False, include_rbac: bool = False) -> list[TechnologyStackCandidate]:
    base_advantages = [
        "Fast iteration for responsive SaaS web apps",
        "Strong TypeScript type safety across frontend and API contracts",
        "PostgreSQL relational modeling fits scheduling and availability",
    ]
    if include_payments:
        base_advantages.append("Clean webhook handling for payment gateway events")
    if include_rbac:
        base_advantages.append("Mature middleware patterns for role-based access control")
    return [
        TechnologyStackCandidate(
            id="stack-react-fastapi",
            name="React + TypeScript + FastAPI + PostgreSQL",
            rationale="Matches BriefReady's own ecosystem and gives reliable scheduling APIs, background notifications, and schema migrations.",
            score=91.5,
            criterion_scores={"fit": 94.0, "velocity": 90.0, "scalability": 89.0, "maintainability": 93.0},
            requirement_ids=req_ids[:4],
            components=[
                TechnologyComponent(role="frontend", name="React 19 + Vite + TypeScript", description="Responsive customer and owner interfaces"),
                TechnologyComponent(role="backend", name="FastAPI (Python)", description="Typed REST APIs and scheduling rules"),
                TechnologyComponent(role="database", name="PostgreSQL", description="ACID transactions for bookings and policies"),
                TechnologyComponent(role="auth", name="Cookie sessions + RBAC", description="Customer, owner, and admin access control"),
            ],
            advantages=base_advantages,
            tradeoffs=["Requires running a separate email/scheduler worker for reminders"],
            alternatives=["Next.js full-stack", "Django + HTMX"],
            compatibility_warnings=[],
            source="rule",
        ),
        TechnologyStackCandidate(
            id="stack-nextjs-prisma",
            name="Next.js + Prisma + PostgreSQL",
            rationale="Unified TypeScript stack with strong landing-page SEO for pricing and waitlist pages.",
            score=84.2,
            criterion_scores={"fit": 86.0, "velocity": 88.0, "scalability": 82.0, "maintainability": 81.0},
            requirement_ids=req_ids[:3],
            components=[
                TechnologyComponent(role="frontend", name="Next.js (App Router)", description="SSR landing page and scheduling app"),
                TechnologyComponent(role="backend", name="Route Handlers / Server Actions", description="Booking and account APIs"),
                TechnologyComponent(role="database", name="PostgreSQL + Prisma", description="Type-safe schema and migrations"),
                TechnologyComponent(role="deployment", name="Vercel", description="Fast preview deployments"),
            ],
            advantages=["Built-in SSR for landing page and pricing", "Single language across frontend and backend"],
            tradeoffs=["Long-running reminder jobs need an external cron/queue service"],
            alternatives=["Remix + PostgreSQL"],
            compatibility_warnings=[],
            source="rule",
        ),
    ]


def build_pulse_stages() -> list[dict[str, Any]]:
    """Build all 3 validated AnalysisResponses and corresponding canonical ledger snapshots."""
    # --- STAGE 1: Initial Product Requirements ---
    s1_reqs = [
        _req(
            "r1", "pulse-auth", RequirementCategory.FEATURE,
            "Customers must be able to register, create appointments, and manage their bookings.",
            RequirementStatus.CONFIRMED,
            _ev(CONV1_TEXT, "customers can register, create appointments, and manage their bookings."),
            change_type="new",
        ),
        _req(
            "r2", "pulse-owner-dash", RequirementCategory.FEATURE,
            "Business owners must have a dashboard to manage their availability.",
            RequirementStatus.CONFIRMED,
            _ev(CONV1_TEXT, "Business owners should have a dashboard to manage availability."),
            change_type="new",
        ),
        _req(
            "r3", "pulse-email", RequirementCategory.FEATURE,
            "The application must send email notifications.",
            RequirementStatus.CONFIRMED,
            _ev(CONV1_TEXT, "We need email notifications"),
            change_type="new",
        ),
        _req(
            "r4", "pulse-landing", RequirementCategory.DELIVERABLE,
            "Provide a modern landing page with pricing and a waitlist.",
            RequirementStatus.UNCLEAR,
            _ev(CONV1_TEXT, "a modern landing page with pricing and a waitlist."),
            modality="required",
            ver_state="uncertain",
            change_type="new",
        ),
        _req(
            "r5", "pulse-responsive", RequirementCategory.CONSTRAINT,
            "The web application must support mobile and desktop browsers.",
            RequirementStatus.CONFIRMED,
            _ev(CONV1_TEXT, "The application should support mobile and desktop browsers."),
            change_type="new",
        ),
        _req(
            "r6", "pulse-deadline", RequirementCategory.DEADLINE,
            "Target launch is approximately six weeks from project start.",
            RequirementStatus.UNCLEAR,
            _ev(CONV1_TEXT, "Our target launch is approximately six weeks from now."),
            modality="preferred",
            ver_state="uncertain",
            change_type="new",
        ),
        _req(
            "r7", "pulse-cancellation", RequirementCategory.CONSTRAINT,
            "Booking cancellation and rescheduling rules have not been specified.",
            RequirementStatus.MISSING,
            [],
            modality="undecided",
            change_type="new",
        ),
        _req(
            "r8", "pulse-budget", RequirementCategory.CONSTRAINT,
            "The project budget has not been specified.",
            RequirementStatus.MISSING,
            [],
            modality="undecided",
            change_type="new",
        ),
    ]
    s1_questions = [
        ClarificationQuestion(
            id="q-cancel",
            question="Can customers cancel or reschedule bookings, and under what rules?",
            priority=1,
            requirement_ids=["r7"],
            reason="Cancellation rules directly affect booking state transitions and email triggers.",
            ambiguity="missing",
            blocking=True,
            suggested_format="Specify the cancellation window, fees, and owner override policy.",
        ),
        ClarificationQuestion(
            id="q-deadline",
            question="What is the exact target launch date, including the year?",
            priority=1,
            requirement_ids=["r6"],
            reason="'Approximately six weeks' is ambiguous without a firm anchor date.",
            ambiguity="unclear",
            blocking=True,
            suggested_format="Date in YYYY-MM-DD format.",
        ),
        ClarificationQuestion(
            id="q-budget",
            question="What is the maximum budget for the first release?",
            priority=1,
            requirement_ids=["r8"],
            reason="Budget determines infrastructure and third-party service choices.",
            ambiguity="missing",
            blocking=True,
            suggested_format="Single amount or range with currency.",
        ),
        ClarificationQuestion(
            id="q-landing",
            question="What visual style and pricing tiers should the landing page display?",
            priority=2,
            requirement_ids=["r4"],
            reason="'Modern' is subjective and pricing tiers are not defined.",
            ambiguity="unclear",
            blocking=False,
            suggested_format="Brand references and pricing tier summary.",
        ),
    ]
    s1_tasks = [
        ActionTask(
            id="t1", title="Define booking data model and auth",
            description="Design PostgreSQL schema for customers, business owners, availability slots, and appointments.",
            priority=1, depends_on=[], requirement_ids=["r1", "r2"], category="design",
            explanation="Core scheduling schema unblocks all API and UI work.",
        ),
        ActionTask(
            id="t2", title="Build customer registration and booking API",
            description="Implement account registration, appointment creation, and booking management endpoints.",
            priority=1, depends_on=["t1"], requirement_ids=["r1"], category="build",
            explanation="Delivers core customer scheduling flow.",
        ),
        ActionTask(
            id="t3", title="Build owner availability dashboard",
            description="Create responsive dashboard for owners to define time slots and inspect bookings.",
            priority=1, depends_on=["t1"], requirement_ids=["r2", "r5"], category="build",
            explanation="Enables business owners to manage schedules.",
        ),
        ActionTask(
            id="t4", title="Integrate email notification triggers",
            description="Send transactional email notifications on booking events.",
            priority=2, depends_on=["t2"], requirement_ids=["r3"], category="integration",
            blocked=True, blocked_reason="Clarify cancellation and reminder rules before finalizing email templates.",
            blocking_clarification_ids=["q-cancel"],
        ),
        ActionTask(
            id="t5", title="Build responsive landing page with pricing and waitlist",
            description="Implement marketing landing page, pricing section, and waitlist capture form.",
            priority=2, depends_on=[], requirement_ids=["r4", "r5"], category="build",
            blocked=True, blocked_reason="Pricing tiers and visual direction need confirmation.",
            blocking_clarification_ids=["q-landing"],
        ),
    ]
    s1_brief = (
        "# Pulse — Product Development Workspace\n\n"
        "## Confirmed scope\n\n"
        "- Responsive SaaS scheduling web application for small businesses (mobile and desktop browsers).\n"
        "- Customer registration, appointment creation, and booking management.\n"
        "- Business owner dashboard for managing availability.\n"
        "- Email notifications.\n\n"
        "## Needs clarification\n\n"
        "- Exact launch date (currently estimated as approximately six weeks).\n"
        "- Landing page visual direction and pricing tiers.\n"
        "- Cancellation/rescheduling policy.\n"
        "- Release budget.\n"
    )
    s1_resp = AnalysisResponse(
        analysis_id="00000000-0000-4000-8000-000000000101",
        chat_title=CONV1_TITLE,
        analysis_status="complete",
        warnings=["Pre-populated demo analysis (no live Gemini call required)."],
        input=ClientInput(text=CONV1_TEXT, source_id="client_request", project_type="software"),
        requirements=s1_reqs,
        extractor_results=[ExtractorResult(extractor="gemini", requirements=s1_reqs)],
        questions=s1_questions,
        tasks=s1_tasks,
        stack_candidates=_stacks(["r1", "r2", "r3", "r5"]),
        brief_markdown=s1_brief,
        verification=VerificationReport(status="needs_review", limitations=["Demo baseline fixture."], semantic_available=False),
    )

    s1_ledger = [
        ProjectRequirementRecord(
            stable_id=r.stable_id,
            requirement=r,
            lifecycle="review" if r.status != RequirementStatus.CONFIRMED else "active",
            review_reason="Needs client clarification." if r.status != RequirementStatus.CONFIRMED else "",
            history=[{"analysis_id": s1_resp.analysis_id, "requirement_id": r.id, "statement": r.statement, "status": r.status.value, "evidence": [e.model_dump(mode="json") for e in r.evidence], "change": "new"}],
        ).model_dump(mode="json")
        for r in s1_reqs
    ]

    # --- STAGE 2: Booking and Payment Updates ---
    s2_reqs = [
        _req(
            "r1", "pulse-cancellation", RequirementCategory.CONSTRAINT,
            "Customers may cancel bookings up to 24 hours before the appointment, and business owners can define their own cancellation policy.",
            RequirementStatus.CONFIRMED,
            _ev(CONV2_TEXT, "Customers should be able to cancel bookings up to 24 hours before the appointment. Business owners need to define their own cancellation policy."),
            change_type="clarified",
        ),
        _req(
            "r2", "pulse-email", RequirementCategory.FEATURE,
            "Send booking confirmation emails and automated reminders 24 hours before appointments.",
            RequirementStatus.CONFIRMED,
            _ev(CONV2_TEXT, "We also want customers to receive booking confirmation emails and reminders 24 hours before appointments."),
            change_type="clarified",
        ),
        _req(
            "r3", "pulse-payments", RequirementCategory.FEATURE,
            "Support online payments via a payment gateway, covering both free and paid bookings.",
            RequirementStatus.CONFIRMED,
            _ev(CONV2_TEXT, "We now want to support online payments using a payment gateway. The system should support both free and paid bookings."),
            change_type="new",
        ),
        _req(
            "r4", "pulse-gcal", RequirementCategory.FEATURE,
            "Support Google Calendar synchronization (nice-to-have, not essential for first release).",
            RequirementStatus.CONFIRMED,
            _ev(CONV2_TEXT, "We would also like Google Calendar synchronization, although it is not essential for the first release."),
            modality="optional",
            change_type="new",
        ),
    ]
    s2_questions = [
        ClarificationQuestion(
            id="q-gateway",
            question="Which payment gateway should be integrated (for example Stripe or Razorpay)?",
            priority=1,
            requirement_ids=["r3"],
            reason="Online payments require selecting a gateway and refund workflow.",
            ambiguity="missing",
            blocking=True,
            suggested_format="Provider name and supported currencies.",
        ),
        ClarificationQuestion(
            id="q-gcal",
            question="Should Google Calendar sync be two-way or one-way export only?",
            priority=3,
            requirement_ids=["r4"],
            reason="Two-way conflict handling adds significant scope.",
            ambiguity="unclear",
            blocking=False,
            suggested_format="One-way or two-way sync.",
        ),
    ]
    s2_tasks = [
        ActionTask(
            id="t1", title="Implement cancellation policy engine",
            description="Support per-owner cancellation policies and the default 24-hour customer cancellation window.",
            priority=1, depends_on=[], requirement_ids=["r1"], category="build",
        ),
        ActionTask(
            id="t2", title="Add confirmation and 24h reminder emails",
            description="Schedule booking confirmation emails immediately and reminder emails 24 hours prior to appointment.",
            priority=1, depends_on=["t1"], requirement_ids=["r2"], category="integration",
        ),
        ActionTask(
            id="t3", title="Integrate online payment gateway",
            description="Support free and paid bookings with payment checkout and webhook reconciliation.",
            priority=2, depends_on=["t1"], requirement_ids=["r3"], category="integration",
            blocked=True, blocked_reason="Payment gateway selection pending.",
            blocking_clarification_ids=["q-gateway"],
        ),
        ActionTask(
            id="t4", title="Optional Google Calendar sync",
            description="Evaluate OAuth calendar sync once core bookings are stable.",
            priority=3, depends_on=["t2"], requirement_ids=["r4"], category="integration",
            conditional=True, preference=True,
        ),
    ]
    s2_brief = (
        "# Pulse — Booking & Payment Updates\n\n"
        "## Updated scope\n\n"
        "- Customer cancellations allowed up to 24 hours before appointments.\n"
        "- Owners can define custom cancellation policies.\n"
        "- Confirmation emails plus automated 24-hour reminders.\n"
        "- Online payments supporting both free and paid bookings.\n\n"
        "## Optional\n\n"
        "- Google Calendar synchronization (not essential for Release 1).\n"
    )
    s2_resp = AnalysisResponse(
        analysis_id="00000000-0000-4000-8000-000000000202",
        chat_title=CONV2_TITLE,
        analysis_status="complete",
        warnings=["Pre-populated demo analysis (no live Gemini call required)."],
        input=ClientInput(text=CONV2_TEXT, source_id="client_request", project_type="software"),
        requirements=s2_reqs,
        extractor_results=[ExtractorResult(extractor="gemini", requirements=s2_reqs)],
        questions=s2_questions,
        tasks=s2_tasks,
        stack_candidates=_stacks(["r1", "r2", "r3"], include_payments=True),
        brief_markdown=s2_brief,
        verification=VerificationReport(status="passed", limitations=["Demo fixture."], semantic_available=False),
    )

    # Evolve ledger from s1 -> s2
    s2_ledger_by_id = {item["stable_id"]: ProjectRequirementRecord.model_validate(item) for item in s1_ledger}
    for r in s2_reqs:
        if r.stable_id in s2_ledger_by_id:
            rec = s2_ledger_by_id[r.stable_id]
            rec.requirement = r
            rec.lifecycle = "active"
            rec.review_reason = ""
            rec.history.append({"analysis_id": s2_resp.analysis_id, "requirement_id": r.id, "statement": r.statement, "status": r.status.value, "evidence": [e.model_dump(mode="json") for e in r.evidence], "change": "clarified"})
        else:
            s2_ledger_by_id[r.stable_id] = ProjectRequirementRecord(
                stable_id=r.stable_id,
                requirement=r,
                lifecycle="active",
                history=[{"analysis_id": s2_resp.analysis_id, "requirement_id": r.id, "statement": r.statement, "status": r.status.value, "evidence": [e.model_dump(mode="json") for e in r.evidence], "change": "new"}],
            )
    s2_ledger = [rec.model_dump(mode="json") for rec in s2_ledger_by_id.values()]

    # --- STAGE 3: Final Scope Adjustments ---
    s3_reqs = [
        _req(
            "r1", "pulse-payments-deferred", RequirementCategory.FEATURE,
            "Online payments are deferred to Release 2 (out of scope for Release 1).",
            RequirementStatus.CONFIRMED,
            _ev(CONV3_TEXT, "Online payments are still important but can be introduced in the second release."),
            modality="optional",
            change_type="possible_change",
        ),
        _req(
            "r2", "pulse-gcal", RequirementCategory.FEATURE,
            "Google Calendar synchronization is moved to a later phase.",
            RequirementStatus.CONFIRMED,
            _ev(CONV3_TEXT, "Google Calendar synchronization should also move to a later phase."),
            modality="optional",
            change_type="clarified",
        ),
        _req(
            "r3", "pulse-admin", RequirementCategory.FEATURE,
            "Provide an administrative dashboard for internal staff to manage business accounts.",
            RequirementStatus.CONFIRMED,
            _ev(CONV3_TEXT, "We need an administrative dashboard where our internal team can manage business accounts."),
            change_type="new",
        ),
        _req(
            "r4", "pulse-rbac", RequirementCategory.FEATURE,
            "Implement role-based access control (RBAC) across customer, owner, and admin roles.",
            RequirementStatus.CONFIRMED,
            _ev(CONV3_TEXT, "We also need role-based access control."),
            change_type="new",
        ),
        _req(
            "r5", "pulse-deadline", RequirementCategory.DEADLINE,
            "Launch date moved forward by one week (approximately five weeks from project start); prioritize core booking experience.",
            RequirementStatus.CONFIRMED,
            _ev(CONV3_TEXT, "The launch date has been moved forward by one week, so please prioritize the core booking experience."),
            modality="required",
            change_type="possible_change",
        ),
    ]
    s3_questions = [
        ClarificationQuestion(
            id="q-rbac",
            question="Which specific actions should each admin role be allowed to perform (suspend account, impersonate, view billing)?",
            priority=2,
            requirement_ids=["r4"],
            reason="Fine-grained RBAC permissions prevent over-broad admin access.",
            ambiguity="unclear",
            blocking=False,
            suggested_format="Permission matrix by role.",
        ),
    ]
    s3_tasks = [
        ActionTask(
            id="t1", title="Prioritize core booking flow and owner dashboard",
            description="Deliver core registration, appointments, availability, cancellation policy, and 24h email reminders within the tightened 5-week schedule.",
            priority=1, depends_on=[], requirement_ids=["r5"], category="build",
        ),
        ActionTask(
            id="t2", title="Implement role-based access control (RBAC)",
            description="Enforce customer, business owner, and internal admin permissions on all API routes.",
            priority=1, depends_on=["t1"], requirement_ids=["r4"], category="build",
        ),
        ActionTask(
            id="t3", title="Build internal administrative dashboard",
            description="Allow internal team to list, inspect, and manage business accounts.",
            priority=2, depends_on=["t2"], requirement_ids=["r3"], category="build",
        ),
        ActionTask(
            id="t4", title="Launch readiness & QA for tightened deadline",
            description="End-to-end verification of booking, email, and RBAC flows before the 5-week launch target.",
            priority=1, depends_on=["t1", "t2", "t3"], requirement_ids=["r5"], category="launch",
        ),
    ]
    s3_brief = (
        "# Pulse — Final Release 1 Scope\n\n"
        "## Release 1 (Prioritized — 5 weeks)\n\n"
        "- Core booking management and customer registration.\n"
        "- Business owner availability dashboard and custom cancellation policies.\n"
        "- Booking confirmation emails and 24-hour reminders.\n"
        "- Internal administrative dashboard for business account management.\n"
        "- Role-based access control (RBAC).\n\n"
        "## Deferred to Release 2\n\n"
        "- Online payments via payment gateway.\n"
        "- Google Calendar synchronization.\n"
    )
    s3_resp = AnalysisResponse(
        analysis_id="00000000-0000-4000-8000-000000000303",
        chat_title=CONV3_TITLE,
        analysis_status="complete",
        warnings=["Pre-populated demo analysis (no live Gemini call required)."],
        input=ClientInput(text=CONV3_TEXT, source_id="client_request", project_type="software"),
        requirements=s3_reqs,
        extractor_results=[ExtractorResult(extractor="gemini", requirements=s3_reqs)],
        questions=s3_questions,
        tasks=s3_tasks,
        stack_candidates=_stacks(["r3", "r4", "r5"], include_rbac=True),
        brief_markdown=s3_brief,
        verification=VerificationReport(status="passed", limitations=["Demo fixture."], semantic_available=False),
    )

    # Evolve ledger from s2 -> s3 with explicit supersession of payments
    s3_ledger_by_id = {item["stable_id"]: ProjectRequirementRecord.model_validate(item) for item in s2_ledger}
    for r in s3_reqs:
        if r.stable_id == "pulse-payments-deferred":
            old_pay = s3_ledger_by_id["pulse-payments"]
            old_pay.lifecycle = "superseded"
            old_pay.superseded_by = "pulse-payments-deferred"
            old_pay.history.append({"analysis_id": s3_resp.analysis_id, "requirement_id": r.id, "statement": r.statement, "status": r.status.value, "evidence": [e.model_dump(mode="json") for e in r.evidence], "change": "superseded"})
            s3_ledger_by_id[r.stable_id] = ProjectRequirementRecord(
                stable_id=r.stable_id,
                requirement=r,
                lifecycle="active",
                history=[{"analysis_id": s3_resp.analysis_id, "requirement_id": r.id, "statement": r.statement, "status": r.status.value, "evidence": [e.model_dump(mode="json") for e in r.evidence], "change": "new"}],
            )
        elif r.stable_id in s3_ledger_by_id:
            rec = s3_ledger_by_id[r.stable_id]
            rec.requirement = r
            rec.lifecycle = "active"
            rec.review_reason = ""
            rec.history.append({"analysis_id": s3_resp.analysis_id, "requirement_id": r.id, "statement": r.statement, "status": r.status.value, "evidence": [e.model_dump(mode="json") for e in r.evidence], "change": "modified"})
        else:
            s3_ledger_by_id[r.stable_id] = ProjectRequirementRecord(
                stable_id=r.stable_id,
                requirement=r,
                lifecycle="active",
                history=[{"analysis_id": s3_resp.analysis_id, "requirement_id": r.id, "statement": r.statement, "status": r.status.value, "evidence": [e.model_dump(mode="json") for e in r.evidence], "change": "new"}],
            )
    s3_ledger = [rec.model_dump(mode="json") for rec in s3_ledger_by_id.values()]

    return [
        {
            "title": CONV1_TITLE,
            "text": CONV1_TEXT,
            "response": s1_resp,
            "ledger": s1_ledger,
            "trigger": "initial_analysis",
            "version_title": "V1 — Initial Requirements",
            "version_description": "Initial booking, owner dashboard, email notifications, and landing page scope.",
            "extra_brief": (
                s1_brief
                + "\n## Editor note\n\n"
                "- Saved revision demonstrating BriefVersion history inside Conversation 1.\n"
            ),
        },
        {
            "title": CONV2_TITLE,
            "text": CONV2_TEXT,
            "response": s2_resp,
            "ledger": s2_ledger,
            "trigger": "project_analysis",
            "version_title": "V2 — Booking and Payments",
            "version_description": "Added 24-hour cancellation rules, reminder emails, online payments, and optional Google Calendar sync.",
            "extra_brief": None,
        },
        {
            "title": CONV3_TITLE,
            "text": CONV3_TEXT,
            "response": s3_resp,
            "ledger": s3_ledger,
            "trigger": "project_analysis",
            "version_title": "V3 — Revised Launch Scope",
            "version_description": "Deferred payments and calendar sync; added admin dashboard, RBAC, and accelerated 5-week launch.",
            "extra_brief": None,
        },
    ]
