# Client Clarification Form Architecture

## Baseline audit

The existing implementation in `backend/app/routes/clarification_form.py` stores forms in a process-local dictionary. It accepts untyped question dictionaries, has no project or creator relationship, does not authenticate management operations, and merges submitted answers into mutable in-memory state. The route is registered directly from `backend/app/main.py`.

The application uses SQLAlchemy 2-style models with string UUID primary keys, PostgreSQL JSONB through a portable JSON type, timezone-aware UTC timestamps, Alembic revisions `0001` through `0009`, and cookie-backed authenticated sessions. Project ownership is enforced by comparing `Project.user_id` with the authenticated `User.id`; private endpoints conventionally return 404 for resources outside the user's scope.

There are no persistent clarification-form models or existing callers that require preservation of the temporary in-memory response shape. The existing analysis and clarification-ranking engines remain out of scope.

## Proposed relationships

`Project 1---N ClarificationForm 1---N ClarificationFormQuestion` and `ClarificationForm 1---N ClarificationFormSubmission 1---N ClarificationFormAnswer`. Forms also reference their creating `User`; submissions optionally reference a reviewing `User`. Project deletion may cascade forms and their dependent draft data, while form deletion cascades questions and submissions. Published historical submissions are retained while the form exists and are never edited by review operations.

Core IDs, ownership, ordering, and uniqueness are relational. Question options, validation configuration, source metadata, and answer values use JSON-compatible columns so the service stays independent of any analysis schema.

## Lifecycle and API boundary

Forms are `draft`, `published`, `closed`, or `revoked`. Drafts are private and editable. Publishing freezes question definitions and enables the public token. Closed, revoked, and expired forms reject public reads and submissions; authorized owners can still review stored submissions. A public token is generated once, exposed only in the creation/public-management response, and stored only as a digest.

Private management endpoints authenticate with the existing session dependency and verify project ownership. Public read and submit endpoints use only the high-entropy token. Public responses contain the published snapshot and submission acknowledgement, never review state or private notes.

Question types are `single_choice`, `multiple_choice`, `short_text`, `long_text`, `number`, `date`, and `boolean`. Choice options use stable IDs. The generic service validates definitions and answers from the stored definition, without importing the analysis engine or requiring an analysis run.

## Future Option B boundary

The future pipeline may map its schema-versioned question output into generic question definitions before calling this service. Persisted client answers may later be mapped back into evidence by a separate adapter. This subsystem will not create canonical requirements, infer question types, generate options, update project context, or trigger analysis.

## Security and compatibility

Raw public tokens are never persisted or logged. Private resource lookups are owner-scoped. Public endpoints are rate-limited using bounded process-local storage and have conservative request/resource limits. Cookie-authenticated state changes follow the existing session/CORS posture; token-only public submission does not require developer cookies. Existing URL paths are preserved where possible, but the insecure unauthenticated creation route becomes an authenticated project-scoped operation.

## Expected files

Production changes are limited to clarification-form schemas, validation/service/token helpers, the clarification route, SQLAlchemy model registration, settings, and a new Alembic migration. Tests and documentation will be added under `backend/tests` and `docs`. No frontend, analysis, conversion, Gemini, or Version Tracker files are part of this feature.

Correction: public question serialization is explicit and excludes source metadata and internal timestamps. Submission limits and canonical idempotency are enforced by the form service; the Phase 2 PostgreSQL locking/concurrency tests remain unverified without a disposable PostgreSQL instance.


## Option B Integration Update

Option B integration is implemented in `backend/app/clarification_form_integration.py` and `backend/alembic/versions/0014_clarification_applications.py` (`clarification_form_applications`). See `docs/CLIENT_CLARIFICATION_INTEGRATION_ARCHITECTURE.md` for details.
