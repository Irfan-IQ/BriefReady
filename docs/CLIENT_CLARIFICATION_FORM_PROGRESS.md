# Client Clarification Form Progress

- Starting commit: `196c746`
- Branch: `main`
- Starting worktree: clean

## Phase checklist

- [x] Phase 1 — repository audit and architecture planning
- [x] Phase 2 — persistent database models
- [x] Phase 3 — Alembic migration and database integration
- [x] Phase 4 — generic question types and API schemas
- [x] Phase 5 — deterministic client answer validation
- [x] Phase 6 — form management and authenticated ownership
- [x] Phase 7 — public token access
- [x] Phase 8 — client submissions and persistence
- [x] Phase 9 — lifecycle, expiry, closing and revocation
- [x] Phase 10 — token rotation and sharing controls
- [x] Phase 11 — limits, idempotency and reliability
- [x] Phase 12 — developer response retrieval and review
- [x] Phase 13 — security and reliability hardening
- [x] Phase 14 — final testing and integration documentation

## Existing limitations

The current route is an in-memory prototype with untyped questions, no authentication, no ownership, no persistent answers, and no migration. The repository has no PostgreSQL connection configured in this environment yet, so live migration verification remains pending.

## Completed changes

Phase 1 documented the baseline, proposed relationships, lifecycle, public/private boundary, question contract, future pipeline boundary, and expected file scope.

Phase 2 added persistent form, question, submission, and answer models with ownership, lifecycle fields, JSON configuration/value storage, and relational uniqueness constraints. Phase 3 added Alembic revision `0010_clarification_forms` with PostgreSQL JSONB-compatible columns and safe downgrade ordering.

## Test results

Phase 1 did not modify production code; existing clarification-ranking tests were not rerun. Phase 2/3 static checks are pending the targeted test run. A live PostgreSQL migration is not yet verified because no test database has been configured.

Phase 4–5 added explicit Pydantic contracts and deterministic answer validation. Phases 6–12 are implemented in the persistent route/service module: ownership, public access, submissions, lifecycle, token rotation, idempotency, and review retrieval.

Phase 6 verification note: private form creation and management use the existing session dependency and owner-scoped project lookup; no second authentication system was introduced.

Phase 7 verification note: public reads resolve only a SHA-256 token digest and expose the published question snapshot.

Phase 8 verification note: submissions validate against stored questions before opening a persistence transaction, and duplicate question answers are prevented by a database constraint.

Phase 9 verification note: expiry is checked on every public request; close and revoke retain private historical submissions while stopping new public access.

Phase 10 verification note: publish and token rotation return the raw token only in the authenticated response; only its digest is persisted.

Phase 11 verification note: public endpoints use bounded existing process-local rate limiting and submissions support durable form-scoped idempotency keys.

Phase 12 verification note: developer retrieval and review operations are owner-scoped, preserve answer JSON, and store review notes separately.

Phase 13 verification note: cross-form IDs are checked in every private lookup, public responses use a dedicated private-data-safe question schema, and raw tokens/answers are not logged by this subsystem.

Phase 1 correction note: persisted JSON options are normalized during answer validation; choice cardinality, special responses, type-specific configuration, bounded defaults, public metadata filtering, project form listing, draft question deletion/duplication/deletion, question limits, and paginated submission listing are implemented. The phase commit is recorded in git history.

Phase 2 correction note: `max_submissions` and migration `0011_clarification_submission_limits` are implemented; submission retries compare canonical answers and respondent fields under a PostgreSQL parent-row lock, public token paths are redacted in application logs, public responses are no-store, request bodies are bounded, and optional trusted `share_url` generation is configured with `CLARIFICATION_FRONTEND_URL`. PostgreSQL concurrency and deployment-level access-log redaction remain unverified here.

Phase 2 test record: `tests/test_clarification_form_contracts.py` passed 9/9. Existing `tests/test_auth.py tests/test_platform.py` passed 19/19 with `ANALYSIS_PROVIDER=mock` and `GEMINI_MOCK_MODE=true`. The same regression command without mock mode was not usable because `en_core_web_sm` is not installed; this is an environment prerequisite, not a clarification-form test failure. `alembic heads` reports `0011_clarification_submission_limits`.

## Remaining work and blockers

The implementation now covers phases 4–14 with generic contracts, deterministic validation, authenticated management, hashed public tokens, lifecycle controls, durable submissions, idempotency keys, review endpoints, public rate limits, and frontend/Option B handover documentation. Verify PostgreSQL-specific migration, locking, and concurrency behavior when a disposable PostgreSQL database is available.

The earlier compile-only verification and unavailable-dependency note describe the pre-fix environment. Subsequent targeted runtime regressions for clarification submissions and expiration handling passed 3/3 in the existing backend virtual environment. Live PostgreSQL migration and concurrency verification remain unverified. No frontend, analysis pipeline, conversion subsystem, or Version Tracker files were changed.


## Option B Integration Status

Option B integration (structured `answer_spec`s, stable requirement provenance, draft generation, durable application tracking, traceable evidence conversion, verification-gated reconciliation, and full APIs) is now implemented. See `docs/CLIENT_CLARIFICATION_INTEGRATION_PROGRESS.md`.
