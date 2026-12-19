"""Deterministic Pulse Booking Platform fixtures derived from the attached Client Project Brief PDF."""

from __future__ import annotations

from typing import Any

from app.analysis.project_ledger import ProjectRequirementRecord
from app.schemas import (
    ActionTask,
    AnalysisResponse,
    ClarificationAnswerSpec,
    ClarificationOptionSpec,
    ClarificationQuestion,
    ClarificationValidationSpec,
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

DEMO_PROJECT_NAME = "Pulse Booking Platform"
DEMO_CLIENT_NAME = "Pulse Technologies"
DEMO_PROJECT_TYPE = "software"
DEMO_PDF_FILENAME = "pulse-booking-platform-client-brief.pdf"
DEMO_PROJECT_DESCRIPTION = (
    "A web-based scheduling and booking platform for independent small service businesses "
    "(salons, tutors, fitness studios, and consultants) and their customers. "
    "Source: Pulse Technologies Client Project Brief (Prepared 19 December 2026, target initial release in 5 weeks)."
)

PULSE_PDF_TEXT = (
    "CLIENT BRIEF / 01 — Pulse Booking Platform\n"
    "A web-based scheduling and booking product for independent businesses and their customers.\n"
    "Client: Pulse Technologies | Project Type: New product development | Prepared: 19 December 2026 | Target Release: Initial release in 5 weeks\n\n"
    "1. Background and opportunity\n"
    "We are building Pulse, a scheduling platform for small service businesses such as salons, tutors, fitness studios and independent consultants. "
    "Many of these businesses still manage appointments through calls, messaging apps or spreadsheets. This creates avoidable admin work, missed appointments and a poor booking experience for customers. "
    "Pulse should give each business a simple way to publish its availability, accept bookings and manage its schedule. "
    "Customers should be able to find an available slot and book without needing to contact the business directly.\n\n"
    "2. Project goals\n"
    "- Self-service booking: A customer can view availability and request a booking through a responsive website.\n"
    "- Business control: An owner can manage services, working hours, appointments and customer details.\n"
    "- Fewer missed appointments: Customers receive clear booking confirmations and reminder notifications.\n"
    "- Reliable foundation: The product supports multiple businesses with appropriate account separation and access control.\n\n"
    "3. Users and primary workflows\n"
    "- Customer: visits a business page, selects a service, chooses an available time, enters contact details and receives a booking confirmation.\n"
    "- Business owner: creates a business profile, configures services and working hours, reviews upcoming appointments, and changes or cancels bookings when needed.\n"
    "- Platform administrator: manages business accounts, handles support issues and can suspend accounts that violate platform rules.\n\n"
    "4. Initial product scope\n"
    "- Public experience: responsive landing page, service listings, business profile and booking flow.\n"
    "- Accounts: customer and business-owner registration, sign-in, password reset and role-based permissions.\n"
    "- Scheduling: service duration, business availability, appointment creation and prevention of overlapping bookings.\n"
    "- Owner dashboard: daily/weekly appointment view, booking details, customer list and basic business settings.\n"
    "- Notifications: booking confirmation email and one reminder before the appointment.\n\n"
    "5. Functional requirements\n"
    "FR-01 (Must): A business owner can create and edit a business profile, including name, description, location and contact details.\n"
    "FR-02 (Must): A business owner can create services with a title, description, duration and price (including free services).\n"
    "FR-03 (Must): A business owner can configure weekly working hours and mark specific dates unavailable.\n"
    "FR-04 (Must): Customers can view available slots and submit a booking with their name, email and phone number.\n"
    "FR-05 (Must): The system prevents two customers from booking the same unavailable slot.\n"
    "FR-06 (Should): Customers receive a booking confirmation email and a reminder approximately 24 hours before the appointment.\n"
    "FR-07 (Should): Customers can cancel a booking up to 24 hours before its start time. The owner can configure a cancellation policy.\n"
    "FR-08 (Must): Owners can view, filter and update appointment status: pending, confirmed, completed or cancelled.\n"
    "FR-09 (Should): An administrator can view and manage business accounts.\n"
    "FR-10 (Must): The application works on current desktop and mobile browsers.\n\n"
    "6. Non-functional expectations\n"
    "- Security: users must only access data belonging to their own account or business; passwords must be securely hashed.\n"
    "- Privacy: collect only the personal information needed to operate bookings and communicate with customers.\n"
    "- Reliability: booking creation must be transactional so simultaneous requests cannot reserve the same slot.\n"
    "- Usability: the booking flow should be understandable without training and usable on a small mobile screen.\n"
    "- Maintainability: use a modular architecture, documented API contracts and automated tests for critical booking rules.\n\n"
    "7. Constraints, assumptions and open questions\n"
    "Current assumptions: The first release is a browser-based application. English is the initial interface language. "
    "Each business manages its own services and availability. Email is the initial notification channel.\n"
    "Not included in the first release: native iOS/Android apps, recurring appointments, subscriptions, advanced analytics, "
    "multi-location inventory and automated marketing campaigns.\n"
    "Questions for the developer: Should bookings be confirmed automatically or require owner approval? "
    "Which time zone should govern each business's availability? "
    "What should happen when a customer cancels inside the 24-hour window? "
    "Should customers be allowed to book without creating an account?\n\n"
    "8. Delivery expectations\n"
    "- Week 1: Confirm requirements, user flows, data model and clickable interface prototype.\n"
    "- Weeks 2-3: Implement authentication, business profiles, service setup, availability and booking flow.\n"
    "- Week 4: Complete owner dashboard, booking management, email notifications and responsive behaviour.\n"
    "- Week 5: Testing, bug fixes, deployment preparation, handover notes and product walkthrough.\n"
    "Client expectation: Please review this brief, identify ambiguities and dependencies, propose a practical technical approach, and flag any scope or timeline risks before implementation begins."
)

SIMULATED_UPDATE_TITLE = "[Simulated] Post-Clarification Scope Decisions"
SIMULATED_UPDATE_TEXT = (
    "SIMULATED CHANGE EXAMPLE (for Version Tracker comparison demonstration only — not from the original PDF):\n\n"
    "Assuming Pulse Technologies replies to the four open questions from Section 7 of the Client Brief:\n"
    "1. Bookings should support configurable confirmation mode per business, defaulting to automatic confirmation.\n"
    "2. Each business sets its own IANA time zone to govern working hours and available slot display.\n"
    "3. Customers attempting to cancel inside the 24-hour window are shown the business's cancellation policy and prompted to contact the owner directly (no automatic self-service cancellation).\n"
    "4. Customers may book as guests without creating an account, with an optional account creation prompt after confirmation."
)

DEMO_SHARED_CONTEXT = (
    f"Source document: {DEMO_PDF_FILENAME}\n"
    "Client: Pulse Technologies | Project Type: New product development\n"
    "Prepared: 19 December 2026 | Target Release: Initial release in 5 weeks\n"
    "Summary: Web-based scheduling and booking platform for salons, tutors, fitness studios, and independent consultants.\n"
    "Assumptions: Browser-based first release, English interface, email notifications, self-managed services/availability per business.\n"
    "Out of scope (Release 1): Native iOS/Android apps, recurring appointments, subscriptions, advanced analytics, multi-location inventory, automated marketing campaigns."
)

DEMO_CONTEXT_FILES = [{"name": DEMO_PDF_FILENAME, "size": len(PULSE_PDF_TEXT)}]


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
    confidence: float = 0.94,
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


def _stacks(req_ids: list[str]) -> list[TechnologyStackCandidate]:
    return [
        TechnologyStackCandidate(
            id="stack-react-fastapi-pg",
            name="React + TypeScript + FastAPI + PostgreSQL",
            rationale="Ideal for transactional slot locking in PostgreSQL, strict API contracts, role-based access control, and fast 5-week delivery.",
            score=92.4,
            criterion_scores={"fit": 95.0, "velocity": 90.0, "scalability": 90.0, "maintainability": 94.0},
            requirement_ids=req_ids[:6],
            components=[
                TechnologyComponent(role="frontend", name="React + Vite + TypeScript", description="Responsive customer booking flow and owner dashboard"),
                TechnologyComponent(role="backend", name="FastAPI (Python)", description="Typed REST APIs with modular booking and policy services"),
                TechnologyComponent(role="database", name="PostgreSQL", description="ACID transactions and exclusion/unique constraints to prevent double-booking"),
                TechnologyComponent(role="auth", name="Session cookies + Argon2/bcrypt + RBAC", description="Tenant isolation for customers, business owners, and platform admins"),
                TechnologyComponent(role="orchestration", name="Transactional Email + Scheduler", description="Booking confirmations and ~24h reminders"),
            ],
            advantages=[
                "PostgreSQL transactional constraints guarantee FR-05 (no double-booking under concurrency)",
                "Clean separation of customer, business owner, and platform admin permissions",
                "OpenAPI contracts generated automatically for maintainability",
            ],
            tradeoffs=["Requires a background job runner or cron for the 24-hour reminder emails"],
            alternatives=["Next.js + Prisma + PostgreSQL", "Django + HTMX + PostgreSQL"],
            compatibility_warnings=[],
            source="rule",
        ),
        TechnologyStackCandidate(
            id="stack-nextjs-prisma-pg",
            name="Next.js + Prisma + PostgreSQL",
            rationale="Unified TypeScript codebase with strong SEO for public business profile and service listing pages.",
            score=85.1,
            criterion_scores={"fit": 87.0, "velocity": 89.0, "scalability": 83.0, "maintainability": 82.0},
            requirement_ids=req_ids[:5],
            components=[
                TechnologyComponent(role="frontend", name="Next.js (App Router)", description="SSR public business pages and mobile-first booking flow"),
                TechnologyComponent(role="backend", name="Route Handlers / Server Actions", description="Booking creation and owner management APIs"),
                TechnologyComponent(role="database", name="PostgreSQL + Prisma", description="Typed schema, migrations, and transactional booking writes"),
                TechnologyComponent(role="orchestration", name="Resend / Postmark + Cron", description="Confirmation and reminder email delivery"),
            ],
            advantages=[
                "Built-in SSR improves discovery of public business profile pages",
                "Single language (TypeScript) across UI and backend logic",
            ],
            tradeoffs=["Reminder scheduling needs an external cron/queue service"],
            alternatives=["Remix + PostgreSQL"],
            compatibility_warnings=[],
            source="rule",
        ),
    ]


def build_pulse_stages() -> list[dict[str, Any]]:
    """Build Stage 1 (authoritative PDF baseline) and Stage 2 (clearly labeled simulated comparison)."""
    t = PULSE_PDF_TEXT

    # --- STAGE 1: Authoritative Pulse Client Brief PDF Baseline ---
    s1_reqs = [
        _req(
            "r1", "pulse-fr01-business-profile", RequirementCategory.FEATURE,
            "FR-01 (Must): Business owners can create and edit a business profile including name, description, location, and contact details.",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-01 (Must): A business owner can create and edit a business profile, including name, description, location and contact details."),
        ),
        _req(
            "r2", "pulse-fr02-services", RequirementCategory.FEATURE,
            "FR-02 (Must): Business owners can create services with title, description, duration, and price (including free services).",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-02 (Must): A business owner can create services with a title, description, duration and price (including free services)."),
        ),
        _req(
            "r3", "pulse-fr03-availability", RequirementCategory.FEATURE,
            "FR-03 (Must): Business owners can configure weekly working hours and mark specific dates unavailable.",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-03 (Must): A business owner can configure weekly working hours and mark specific dates unavailable."),
        ),
        _req(
            "r4", "pulse-fr04-customer-booking", RequirementCategory.FEATURE,
            "FR-04 (Must): Customers can view available slots and submit a booking with name, email, and phone number.",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-04 (Must): Customers can view available slots and submit a booking with their name, email and phone number."),
        ),
        _req(
            "r5", "pulse-fr05-no-double-booking", RequirementCategory.FEATURE,
            "FR-05 (Must): Transactional booking creation prevents two customers from booking the same unavailable slot.",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-05 (Must): The system prevents two customers from booking the same unavailable slot."),
        ),
        _req(
            "r6", "pulse-fr06-notifications", RequirementCategory.FEATURE,
            "FR-06 (Should): Customers receive a booking confirmation email and a reminder approximately 24 hours before the appointment.",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-06 (Should): Customers receive a booking confirmation email and a reminder approximately 24 hours before the appointment."),
            modality="preferred",
        ),
        _req(
            "r7", "pulse-fr07-cancellation", RequirementCategory.FEATURE,
            "FR-07 (Should): Customers can cancel bookings up to 24 hours before start time; owners can configure a cancellation policy.",
            RequirementStatus.UNCLEAR,
            _ev(t, "FR-07 (Should): Customers can cancel a booking up to 24 hours before its start time. The owner can configure a cancellation policy."),
            modality="preferred",
            confidence=0.82,
            ver_state="uncertain",
        ),
        _req(
            "r8", "pulse-fr08-owner-status", RequirementCategory.FEATURE,
            "FR-08 (Must): Business owners can view, filter, and update appointment status (pending, confirmed, completed, or cancelled).",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-08 (Must): Owners can view, filter and update appointment status: pending, confirmed, completed or cancelled."),
        ),
        _req(
            "r9", "pulse-fr09-admin-accounts", RequirementCategory.FEATURE,
            "FR-09 (Should): Platform administrators can view, manage, and suspend business accounts violating platform rules.",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-09 (Should): An administrator can view and manage business accounts."),
            modality="preferred",
        ),
        _req(
            "r10", "pulse-fr10-responsive-web", RequirementCategory.CONSTRAINT,
            "FR-10 (Must): Responsive web application supporting current desktop and mobile browsers without training.",
            RequirementStatus.CONFIRMED,
            _ev(t, "FR-10 (Must): The application works on current desktop and mobile browsers."),
        ),
        _req(
            "r11", "pulse-accounts-rbac", RequirementCategory.FEATURE,
            "Customer and business-owner registration, sign-in, password reset, and role-based permissions with strict tenant isolation.",
            RequirementStatus.CONFIRMED,
            _ev(t, "Accounts: customer and business-owner registration, sign-in, password reset and role-based permissions."),
        ),
        _req(
            "r12", "pulse-nfr-security-privacy", RequirementCategory.CONSTRAINT,
            "Security & privacy: users access only their own account/business data, passwords are securely hashed, and only booking-necessary PII is collected.",
            RequirementStatus.CONFIRMED,
            _ev(t, "Security: users must only access data belonging to their own account or business; passwords must be securely hashed."),
        ),
        _req(
            "r13", "pulse-nfr-maintainability", RequirementCategory.CONSTRAINT,
            "Maintainability: modular architecture, documented API contracts, and automated tests for critical booking rules.",
            RequirementStatus.CONFIRMED,
            _ev(t, "Maintainability: use a modular architecture, documented API contracts and automated tests for critical booking rules."),
        ),
        _req(
            "r14", "pulse-out-of-scope-r1", RequirementCategory.CONSTRAINT,
            "Excluded from Release 1: native iOS/Android apps, recurring appointments, subscriptions, advanced analytics, multi-location inventory, and automated marketing campaigns.",
            RequirementStatus.CONFIRMED,
            _ev(t, "Not included in the first release: native iOS/Android apps, recurring appointments, subscriptions, advanced analytics, multi-location inventory and automated marketing campaigns."),
            polarity="negative",
        ),
        _req(
            "r15", "pulse-timeline-5weeks", RequirementCategory.DEADLINE,
            "Target initial release in 5 weeks: Week 1 design/data model, Weeks 2-3 core auth/booking, Week 4 dashboard/notifications, Week 5 QA/handover.",
            RequirementStatus.CONFIRMED,
            _ev(t, "Target Release: Initial release in 5 weeks"),
        ),
        _req(
            "r16", "pulse-open-q-confirmation-mode", RequirementCategory.FEATURE,
            "Unresolved: whether new bookings are confirmed automatically or require explicit business-owner approval.",
            RequirementStatus.MISSING,
            _ev(t, "Should bookings be confirmed automatically or require owner approval?"),
            modality="undecided",
            confidence=0.65,
            ver_state="uncertain",
        ),
        _req(
            "r17", "pulse-open-q-timezone", RequirementCategory.CONSTRAINT,
            "Unresolved: which time zone governs each business's working hours and available booking slots.",
            RequirementStatus.MISSING,
            _ev(t, "Which time zone should govern each business's availability?"),
            modality="undecided",
            confidence=0.65,
            ver_state="uncertain",
        ),
        _req(
            "r18", "pulse-open-q-guest-booking", RequirementCategory.FEATURE,
            "Unresolved: whether customers can submit a booking as a guest without creating an account.",
            RequirementStatus.MISSING,
            _ev(t, "Should customers be allowed to book without creating an account?"),
            modality="undecided",
            confidence=0.65,
            ver_state="uncertain",
        ),
    ]

    s1_questions = [
        ClarificationQuestion(
            id="pq-confirmation-mode",
            question="Should bookings be confirmed automatically or require owner approval?",
            priority=1,
            requirement_ids=["pulse-open-q-confirmation-mode"],
            reason="Raised in Section 7 of the Pulse PDF; affects booking status workflow (pending vs confirmed) and confirmation email timing.",
            ambiguity="missing",
            blocking=True,
            suggested_format="Select one confirmation mode.",
            answer_spec=ClarificationAnswerSpec(
                question_type="single_choice",
                options=[
                    ClarificationOptionSpec(id="auto_confirm", label="Confirm automatically when a slot is available"),
                    ClarificationOptionSpec(id="owner_approval", label="Require business owner approval (starts as pending)"),
                    ClarificationOptionSpec(id="configurable", label="Configurable per business"),
                ],
                validation_config=ClarificationValidationSpec(allow_other=True, allow_unsure=True),
            ),
        ),
        ClarificationQuestion(
            id="pq-timezone",
            question="Which time zone should govern each business's availability?",
            priority=1,
            requirement_ids=["pulse-open-q-timezone"],
            reason="Raised in Section 7 of the Pulse PDF; determines slot generation, reminders (24h prior), and cancellation cutoffs.",
            ambiguity="missing",
            blocking=True,
            suggested_format="Select how availability time zones should work.",
            answer_spec=ClarificationAnswerSpec(
                question_type="single_choice",
                options=[
                    ClarificationOptionSpec(id="business_tz", label="Each business configures its own time zone"),
                    ClarificationOptionSpec(id="single_default_tz", label="Single default platform time zone for Release 1"),
                    ClarificationOptionSpec(id="viewer_tz_convert", label="Store in business time zone and display in customer's local time zone"),
                ],
                validation_config=ClarificationValidationSpec(allow_other=True, allow_unsure=True),
            ),
        ),
        ClarificationQuestion(
            id="pq-late-cancellation",
            question="What should happen when a customer cancels inside the 24-hour window?",
            priority=1,
            requirement_ids=["pulse-fr07-cancellation"],
            reason="Raised in Section 7 of the Pulse PDF; FR-07 allows cancellation up to 24h prior, but inside-24h handling is undefined.",
            ambiguity="unclear",
            blocking=True,
            suggested_format="Describe or select the expected late-cancellation rule.",
            answer_spec=ClarificationAnswerSpec(
                question_type="single_choice",
                options=[
                    ClarificationOptionSpec(id="block_contact_owner", label="Block self-service cancellation and ask customer to contact the owner"),
                    ClarificationOptionSpec(id="allow_flagged", label="Allow cancellation but mark it as late for owner review"),
                    ClarificationOptionSpec(id="owner_policy", label="Follow each business owner's custom cancellation policy"),
                ],
                validation_config=ClarificationValidationSpec(allow_other=True, allow_unsure=True),
            ),
        ),
        ClarificationQuestion(
            id="pq-guest-booking",
            question="Should customers be allowed to book without creating an account?",
            priority=2,
            requirement_ids=["pulse-open-q-guest-booking"],
            reason="Raised in Section 7 of the Pulse PDF; changes the customer onboarding flow, security rules, and booking management UX.",
            ambiguity="missing",
            blocking=True,
            suggested_format="Choose Yes or No.",
            answer_spec=ClarificationAnswerSpec(
                question_type="boolean",
            ),
        ),
        ClarificationQuestion(
            id="pq-reminder-window",
            question="How early should the email provider credentials and sender domain be ready before Week 4?",
            priority=3,
            requirement_ids=["pulse-fr06-notifications"],
            reason="FR-06 requires confirmation and ~24h reminder emails in Week 4; sender verification can take time.",
            ambiguity="unclear",
            blocking=False,
            suggested_format="Provide any email provider preference or notes.",
            answer_spec=ClarificationAnswerSpec(
                question_type="short_text",
            ),
        ),
    ]

    s1_tasks = [
        ActionTask(
            id="t1",
            title="Week 1: Confirm open questions, user flows, data model & prototype",
            description="Resolve the 4 Section 7 questions, finalize tenant-isolated schema, and deliver clickable booking flow prototype.",
            category="discovery",
            priority=1,
            requirement_ids=["pulse-open-q-confirmation-mode", "pulse-open-q-timezone", "pulse-fr07-cancellation", "pulse-open-q-guest-booking"],
            depends_on=[],
            blocked_by_question_ids=["pq-confirmation-mode", "pq-timezone", "pq-late-cancellation", "pq-guest-booking"],
            status="blocked",
            phase="Week 1",
        ),
        ActionTask(
            id="t2",
            title="Weeks 2–3: Auth, RBAC, business profiles & service management",
            description="Implement customer/owner/admin registration, sign-in, password reset, hashed passwords, FR-01 profiles, and FR-02 services.",
            category="build",
            priority=1,
            requirement_ids=["pulse-accounts-rbac", "pulse-fr01-business-profile", "pulse-fr02-services", "pulse-nfr-security-privacy"],
            depends_on=["t1"],
            blocked_by_question_ids=[],
            status="blocked",
            phase="Weeks 2–3",
        ),
        ActionTask(
            id="t3",
            title="Weeks 2–3: Availability engine & transactional slot booking",
            description="Build weekly hours and unavailable dates (FR-03), public slot discovery (FR-04), and transactional double-booking prevention (FR-05).",
            category="build",
            priority=1,
            requirement_ids=["pulse-fr03-availability", "pulse-fr04-customer-booking", "pulse-fr05-no-double-booking"],
            depends_on=["t2"],
            blocked_by_question_ids=["pq-timezone", "pq-guest-booking"],
            status="blocked",
            phase="Weeks 2–3",
        ),
        ActionTask(
            id="t4",
            title="Week 4: Owner dashboard, status management & admin panel",
            description="Implement daily/weekly views, booking filter/status updates (FR-08), cancellation policy (FR-07), and admin business management (FR-09).",
            category="build",
            priority=2,
            requirement_ids=["pulse-fr08-owner-status", "pulse-fr07-cancellation", "pulse-fr09-admin-accounts"],
            depends_on=["t3"],
            blocked_by_question_ids=["pq-late-cancellation"],
            status="blocked",
            phase="Week 4",
        ),
        ActionTask(
            id="t5",
            title="Week 4: Confirmation & 24-hour reminder emails",
            description="Send transactional booking confirmation emails and scheduled ~24-hour reminders (FR-06).",
            category="build",
            priority=2,
            requirement_ids=["pulse-fr06-notifications"],
            depends_on=["t3"],
            blocked_by_question_ids=[],
            status="blocked",
            phase="Week 4",
        ),
        ActionTask(
            id="t6",
            title="Week 5: Automated booking tests, responsive QA & handover",
            description="Verify FR-10 desktop/mobile browsers, concurrency tests for FR-05, API contract docs, deployment prep, and client walkthrough.",
            category="testing",
            priority=2,
            requirement_ids=["pulse-fr10-responsive-web", "pulse-nfr-maintainability", "pulse-timeline-5weeks"],
            depends_on=["t4", "t5"],
            blocked_by_question_ids=[],
            status="blocked",
            phase="Week 5",
        ),
    ]

    s1_brief = (
        "# Pulse Booking Platform — Client Project Brief\n\n"
        "**Client:** Pulse Technologies  \n"
        "**Project Type:** New product development  \n"
        "**Prepared:** 19 December 2026  \n"
        "**Target Release:** Initial release in 5 weeks  \n"
        f"**Source Document:** `{DEMO_PDF_FILENAME}`\n\n"
        "## 1. Background & Opportunity\n"
        "A web-based scheduling and booking platform for independent small service businesses (salons, tutors, fitness studios, and consultants) "
        "to replace manual calls, messaging apps, and spreadsheets with self-service online booking.\n\n"
        "## 2. Functional Requirements (Release 1)\n"
        "- **FR-01 (Must):** Business profile creation/editing (name, description, location, contact details).\n"
        "- **FR-02 (Must):** Service management (title, description, duration, price including free services).\n"
        "- **FR-03 (Must):** Weekly working hours and specific unavailable dates.\n"
        "- **FR-04 (Must):** Public slot discovery and booking submission (name, email, phone).\n"
        "- **FR-05 (Must):** Transactional prevention of overlapping/double-booked slots.\n"
        "- **FR-06 (Should):** Booking confirmation email and ~24-hour reminder.\n"
        "- **FR-07 (Should):** Cancellation up to 24 hours prior with configurable owner policy.\n"
        "- **FR-08 (Must):** Owner view, filter, and update appointment status (`pending`, `confirmed`, `completed`, `cancelled`).\n"
        "- **FR-09 (Should):** Platform administrator view and management of business accounts.\n"
        "- **FR-10 (Must):** Responsive support for current desktop and mobile browsers.\n\n"
        "## 3. Non-Functional Expectations\n"
        "- **Security:** Tenant-isolated data access and securely hashed passwords.\n"
        "- **Privacy:** Collect only booking-necessary personal information.\n"
        "- **Reliability:** Transactional booking creation under concurrent requests.\n"
        "- **Usability:** Intuitive, mobile-first booking flow requiring no training.\n"
        "- **Maintainability:** Modular architecture, documented API contracts, and automated tests for booking rules.\n\n"
        "## 4. Assumptions & Out of Scope (Release 1)\n"
        "- **Assumptions:** Browser-based first release, English UI, self-managed services/availability per business, email notifications.\n"
        "- **Excluded:** Native iOS/Android apps, recurring appointments, subscriptions, advanced analytics, multi-location inventory, automated marketing campaigns.\n\n"
        "## 5. Open Questions Requiring Client Confirmation\n"
        "1. Should bookings be confirmed automatically or require owner approval?\n"
        "2. Which time zone should govern each business's availability?\n"
        "3. What should happen when a customer cancels inside the 24-hour window?\n"
        "4. Should customers be allowed to book without creating an account?\n\n"
        "## 6. 5-Week Delivery Milestones\n"
        "- **Week 1:** Confirm requirements, user flows, data model, and clickable prototype.\n"
        "- **Weeks 2–3:** Authentication, business profiles, services, availability, and booking flow.\n"
        "- **Week 4:** Owner dashboard, booking management, email notifications, and responsive behaviour.\n"
        "- **Week 5:** Testing, bug fixes, deployment prep, handover notes, and walkthrough.\n"
    )

    s1_resp = AnalysisResponse(
        analysis_id="demo-pulse-pdf-v1",
        chat_title="Pulse Client Brief (PDF)",
        project_type="software",
        input=ClientInput(text=PULSE_PDF_TEXT),
        requirements=s1_reqs,
        extractor_results=[
            ExtractorResult(
                extractor="gemini",
                title="Pulse Booking Platform",
                objective="Deliver a responsive web-based scheduling and booking platform for independent service businesses in 5 weeks.",
                requirements=s1_reqs,
            ),
        ],
        questions=s1_questions,
        brief_markdown=s1_brief,
        tasks=s1_tasks,
        stack_candidates=_stacks([r.id for r in s1_reqs]),
        warnings=[
            "4 open questions from Section 7 of the Pulse PDF must be resolved in Week 1 before locking the booking state machine.",
            "5-week initial release timeline is tight if email sender verification or policy rules are delayed.",
        ],
        verification=VerificationReport(
            status="passed",
            limitations=["Seeded from the attached Pulse Technologies Client Project Brief PDF (19 December 2026)."],
            semantic_available=False,
        ),
    )

    s1_ledger = [
        ProjectRequirementRecord(
            stable_id=r.stable_id or r.id,
            requirement=r,
            lifecycle="review" if r.status in {RequirementStatus.MISSING, RequirementStatus.UNCLEAR} else "active",
            review_reason="Open question from Pulse PDF Section 7" if r.status == RequirementStatus.MISSING else ("Cancellation inside 24h needs clarification" if r.status == RequirementStatus.UNCLEAR else ""),
            history=[{
                "analysis_id": s1_resp.analysis_id,
                "requirement_id": r.id,
                "statement": r.statement,
                "status": r.status.value,
                "evidence": [e.model_dump(mode="json") for e in r.evidence],
                "change": "new",
            }],
        ).model_dump(mode="json")
        for r in s1_reqs
    ]

    # --- STAGE 2: Clearly Labeled SIMULATED Change Example for Version Tracker Comparison ---
    st = SIMULATED_UPDATE_TEXT
    s2_reqs = [
        _req(
            "r16", "pulse-open-q-confirmation-mode", RequirementCategory.FEATURE,
            "[Simulated] Bookings support configurable confirmation mode per business, defaulting to automatic confirmation.",
            RequirementStatus.CONFIRMED,
            _ev(st, "1. Bookings should support configurable confirmation mode per business, defaulting to automatic confirmation."),
            change_type="clarified",
        ),
        _req(
            "r17", "pulse-open-q-timezone", RequirementCategory.CONSTRAINT,
            "[Simulated] Each business configures its own IANA time zone to govern working hours and slot display.",
            RequirementStatus.CONFIRMED,
            _ev(st, "2. Each business sets its own IANA time zone to govern working hours and available slot display."),
            change_type="clarified",
        ),
        _req(
            "r7", "pulse-fr07-cancellation", RequirementCategory.FEATURE,
            "[Simulated] FR-07 clarified: inside the 24-hour window, self-service cancellation is disabled and customers are directed to contact the business owner.",
            RequirementStatus.CONFIRMED,
            _ev(st, "3. Customers attempting to cancel inside the 24-hour window are shown the business's cancellation policy and prompted to contact the owner directly (no automatic self-service cancellation)."),
            change_type="clarified",
            modality="preferred",
        ),
        _req(
            "r18", "pulse-open-q-guest-booking", RequirementCategory.FEATURE,
            "[Simulated] Customers may book as guests without creating an account, with an optional account prompt after confirmation.",
            RequirementStatus.CONFIRMED,
            _ev(st, "4. Customers may book as guests without creating an account, with an optional account creation prompt after confirmation."),
            change_type="clarified",
        ),
    ]

    s2_brief = (
        "# Pulse Booking Platform — [Simulated] Post-Clarification Update\n\n"
        "> **Simulated change notice:** This stage simulates client answers to Section 7 of the Pulse PDF "
        "to demonstrate BriefReady's Version Tracker comparison. It is not part of the original attached PDF.\n\n"
        "## Simulated Resolutions\n"
        "- **Confirmation mode:** Configurable per business; defaults to automatic confirmation.\n"
        "- **Time zones:** Per-business IANA time zone governs availability and slot display.\n"
        "- **Late cancellations (<24h):** Self-service disabled; customers are shown the policy and prompted to contact the owner.\n"
        "- **Guest booking:** Enabled without requiring an account, with optional post-booking signup.\n"
    )

    s2_resp = AnalysisResponse(
        analysis_id="demo-pulse-simulated-v2",
        chat_title=SIMULATED_UPDATE_TITLE,
        project_type="software",
        input=ClientInput(text=SIMULATED_UPDATE_TEXT),
        requirements=s2_reqs,
        extractor_results=[
            ExtractorResult(
                extractor="gemini",
                title="Pulse Booking Platform — [Simulated] Scope Decisions",
                objective="Demonstrate Version Tracker requirement evolution after resolving the 4 open questions from the Pulse PDF.",
                requirements=s2_reqs,
            ),
        ],
        questions=[],
        brief_markdown=s2_brief,
        tasks=[],
        stack_candidates=_stacks([r.id for r in s1_reqs]),
        warnings=[
            "SIMULATED DATA: Represents hypothetical answers to Section 7 open questions for Version Tracker comparison demo only.",
        ],
        verification=VerificationReport(
            status="passed",
            limitations=["Simulated comparison snapshot; original baseline is V1 from the attached Pulse PDF."],
            semantic_available=False,
        ),
    )

    s2_ledger_by_id = {item["stable_id"]: ProjectRequirementRecord.model_validate(item) for item in s1_ledger}
    for r in s2_reqs:
        sid = r.stable_id or r.id
        rec = s2_ledger_by_id[sid]
        rec.requirement = r
        rec.lifecycle = "active"
        rec.review_reason = ""
        rec.history.append({
            "analysis_id": s2_resp.analysis_id,
            "requirement_id": r.id,
            "statement": r.statement,
            "status": r.status.value,
            "evidence": [e.model_dump(mode="json") for e in r.evidence],
            "change": r.change_type or "modified",
        })
    s2_ledger = [rec.model_dump(mode="json") for rec in s2_ledger_by_id.values()]

    return [
        {
            "title": "Pulse Client Brief (PDF)",
            "text": PULSE_PDF_TEXT,
            "response": s1_resp,
            "ledger": s1_ledger,
            "trigger": "initial_analysis",
            "version_title": "V1 — Pulse Client Brief (PDF Baseline)",
            "version_description": "Authoritative baseline extracted from pulse-booking-platform-client-brief.pdf (FR-01–FR-10, NFRs, assumptions, and 4 open questions).",
            "extra_brief": None,
        },
        {
            "title": SIMULATED_UPDATE_TITLE,
            "text": SIMULATED_UPDATE_TEXT,
            "response": s2_resp,
            "ledger": s2_ledger,
            "trigger": "project_analysis",
            "version_title": "V2 — [Simulated] Post-Clarification Decisions",
            "version_description": "Simulated comparison version resolving the 4 open questions from Section 7 (clearly marked as simulated for demo purposes).",
            "extra_brief": None,
        },
    ]
