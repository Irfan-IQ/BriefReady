# Client Clarification Form API

Base URL: `/api/v1/clarification-form`. Private endpoints use the existing authenticated session cookie and project ownership checks. Public endpoints use the opaque token returned once by publish/rotate-token.

Public access is token-gated and never authenticates a developer session.

Answers are persisted only after the complete submission validates successfully.

Lifecycle transitions prevent editing after publication and reject public access after close, revoke, or expiration.

Rotation invalidates the previous token immediately.

Idempotency keys make safe client retries return the original submission; reusing a key with different answers or respondent fields returns 409.

Review status and developer notes are private owner-only fields.

Additional management endpoints are `GET /projects/{project_id}`, `DELETE /manage/{form_id}/questions/{question_id}`, `POST /manage/{form_id}/duplicate`, and `DELETE /manage/{form_id}` for owned projects and drafts. Forms expose a draft-configurable `max_submissions` from 1 through 100; existing historical counts are preserved and used during migration backfill.

Public responses use `Cache-Control: no-store` and `Referrer-Policy: no-referrer`. Application request logs redact public token paths; Uvicorn and reverse-proxy access logs require deployment-level path redaction. An optional trusted `CLARIFICATION_FRONTEND_URL` produces `share_url` on publication/rotation. Multi-process deployments need an external shared rate limiter.

Public read and submit operations are rate-limited with conservative per-IP limits.

## Management

- `POST /` — create a draft. Body: `{project_id,title,description,brief_summary,expires_at,questions}`.
- `GET /manage/{form_id}` — retrieve a private form.
- `PATCH /manage/{form_id}` — edit draft metadata.
- `POST /manage/{form_id}/questions` and `PATCH /manage/{form_id}/questions/{question_id}` — add/edit draft questions.
- `POST /manage/{form_id}/questions/order` — reorder with `{question_ids:[...]}`.
- `POST /manage/{form_id}/publish` — publish and return `{...form,public_token}`.
- `POST /manage/{form_id}/rotate-token` — invalidate the previous token and return a new one.
- `POST /manage/{form_id}/close` or `/revoke` — stop public access/submission.
- `GET /manage/{form_id}/submissions` and `GET .../{submission_id}` — retrieve answers privately.
- `PATCH .../{submission_id}/review` — body `{review_status:"reviewed"|"unreviewed",developer_note}`.

## Public workflow

`GET /{token}` returns the published title, description, summary, ordered questions, options, and validation configuration. `POST /{token}/submit` accepts `{answers:{question_id:value},respondent_name?,respondent_email?,idempotency_key?}`. The same idempotency key for the same form returns the original saved submission. Public responses never expose review state or notes.

Question types are `single_choice`, `multiple_choice`, `short_text`, `long_text`, `number`, `date`, and `boolean`. Choice values use stable option IDs. An Other value is `{selected:["__other__"],other_text:"..."}`; uncertainty is `"__unsure__"` inside the selected list when enabled. Dates are ISO `YYYY-MM-DD`; numbers are finite JSON numbers; booleans are actual JSON booleans.

Forms move `draft -> published -> closed` or `revoked`. Expiration is checked on every public request. Published questions are immutable. Stored submissions remain available to the owner after close, revoke, or expiry. Tokens are hashed with SHA-256 in the database and must be treated as credentials. Public reads are limited to 60/minute per client IP and submissions to 10/minute per client IP using the existing bounded process-local limiter.

Example:

```bash
curl -X POST http://localhost:8000/api/v1/clarification-form \
  -H 'Content-Type: application/json' -H 'Cookie: briefready_session=...' \
  -d '{"project_id":"PROJECT_ID","title":"Launch questions","brief_summary":"Confirm scope","questions":[{"question_text":"Budget?","question_type":"number","required":true,"display_order":1}]}'

curl -X POST http://localhost:8000/api/v1/clarification-form/manage/FORM_ID/publish \
  -H 'Cookie: briefready_session=...'

curl http://localhost:8000/api/v1/clarification-form/PUBLIC_TOKEN
curl -X POST http://localhost:8000/api/v1/clarification-form/PUBLIC_TOKEN/submit \
  -H 'Content-Type: application/json' \
  -d '{"answers":{"QUESTION_ID":5000},"idempotency_key":"client-submit-001"}'
```

Validation failures return HTTP 422. Missing/expired/revoked public forms return 404. Unauthorized private resources return 401/404 according to the existing application conventions.


## Option B Integration Endpoints

- `POST /projects/{project_id}/suggestions` — preview TOPSIS-ranked Option B questions with `answer_spec`, `provenance`, `ledger_fingerprint`, and private `proposed_brief_summary`.
- `POST /projects/{project_id}/generate` — atomically create an editable `draft` form from selected suggestions (validates `expected_ledger_fingerprint`, returns `409` on stale state).
- `POST /manage/{form_id}/questions/{question_id}/confirm-linkage` — owner confirmation of requirement linkage after substantive draft edits.
- `POST /manage/{form_id}/submissions/{submission_id}/apply-preview` — deterministic preview of selected persisted answers, linked requirements, and eligibility without calling Gemini.
- `POST /manage/{form_id}/submissions/{submission_id}/apply` — apply selected reviewed answers (`{question_ids, request_token, expected_ledger_fingerprint?, chat_id?}`) through Option B and reconcile into `Project.requirement_ledger`.
- `GET /manage/{form_id}/submissions/{submission_id}/application` — retrieve durable application status, `resulting_analysis_run_id`, `result_summary`, and `failure_code`.

Error codes: `409` (`submission_not_reviewed`, `stale_project_state`, `idempotency_conflict`, `already_applied`, `application_in_progress`, `attempt_superseded`), `422` (`empty_selection`, `invalid_selection`, `no_meaningful_answers`, `selection_too_large`, `source_too_large`), `503` (`provider_unavailable`), `504` (`provider_timeout`).

## Standalone Chat & One-Click Generation

Authenticated developers can generate, customize, publish, share, and review clarification forms from **standalone chats** (chats with `project_id = NULL`) without creating an artificial project.

### New atomic one-click endpoints

- `POST /projects/{project_id}/generate-and-publish` — atomically generates a draft from project suggestions/analysis run, validates question provenance freshness against `Project.requirement_ledger`, publishes with a cryptographically secure token (storing only its SHA-256 digest), commits in a single transaction, and returns `PublishResponse` (`public_token`, `share_url`). Rolls back entirely on any failure.
- `POST /chats/{chat_id}/generate-and-publish` — standalone counterpart anchored to `chat_id` and `analysis_run_id` (`source_type` must be `"analysis_run"`). Stores `project_id = NULL`, `chat_id = chat.id`, `created_by_user_id = current_user.id`. Skips project-ledger freshness checks because no project ledger exists.

### Standalone draft & management endpoints

- `POST /` — now accepts either `project_id` or `chat_id` (exactly one required). Standalone manual drafts validate ownership of the project-less chat.
- `POST /chats/{chat_id}/suggestions` — preview ranked questions from a standalone chat's `analysis_run`.
- `POST /chats/{chat_id}/generate` — create an editable standalone `draft` form.
- `GET /chats/{chat_id}` — list standalone forms owned by the current user for that chat.
- `POST /manage/{form_id}/duplicate` — preserves `chat_id` when duplicating a standalone draft.

### Security & limitations

- Cross-user chat access, cross-chat `analysis_run_id` references, and unauthenticated management requests are rejected.
- `brief_summary` remains private unless explicitly supplied by the developer on generation.
- Standalone forms support full response viewing, developer notes, and review status tracking, but `apply-preview` and `apply` return `409` because standalone chats have no project requirement ledger.
