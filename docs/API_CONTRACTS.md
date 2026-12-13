# API contracts

The API base URL is `http://localhost:8000`. JSON keys use `snake_case`; the TypeScript interfaces deliberately use the same keys. `backend/app/schemas.py` is the runtime validation source, `frontend/src/types/api.ts` mirrors it, and `shared/fixtures/` supplies cross-language examples. All offsets are zero-based character positions in the original `ClientInput.text`, with `start` inclusive and `end` exclusive. The quoted substring must equal `text[start:end]` and `source_id` must match the input.

## Implemented

### `GET /api/v1/health`

No authentication, database, or AI key required. Returns HTTP 200:

```json
{"status":"ok"}
```

FastAPI also exposes generated OpenAPI at `/openapi.json` and interactive docs at `/docs`.

## Optional Gmail connector

When `GMAIL_ENABLED=true` and the server has complete Google OAuth configuration, `/api/v1/gmail` exposes connect, callback, status, account, disconnect, search/list, message detail, thread detail, selected import, clarification reply preview, and draft create/update routes. It uses an HttpOnly session cookie and never returns credentials or sends mail. Disabled or incomplete configuration returns 503 for Gmail routes; existing API routes remain available. Gmail-imported projects require that same cookie on their normal project/chat/analysis routes. The frontend sends `credentials: 'include'`.

The complete request and response schemas, error codes, offset mapping, examples, and deployment setup are in [Gmail integration](GMAIL_INTEGRATION.md). Runtime Pydantic models are in `backend/app/integrations/gmail/schemas.py`; the TypeScript mirror is `frontend/src/types/gmail.ts`. `ImportResponse.analysis` is the existing `AnalysisRunRead` contract, with no separate email extraction schema. `source_metadata.messages[]` maps analysis evidence spans back to individual original emails. Draft requests require a session-owned imported analysis and do not expose a send operation.

## Authentication and guest mode

Account endpoints are mounted at `/auth` (`signup`, `login`, `logout`, `me`, and `migrate-guest`). `signup` opens a session directly and returns `{ user }` — there is no email verification, Google OAuth sign-in, or password reset flow. Authenticated sessions use an `HttpOnly`, `SameSite=Lax` opaque session cookie (`briefready_session`) backed by the `sessions` table.

Guests browse without an account using browser `localStorage` (`briefready:guest:v1`) and call only the stateless `POST /api/v1/analyze` endpoint; guest data is never persisted on the server until sign-in, when `POST /auth/migrate-guest` replays the local snapshot idempotently per `migration_token`. Stateless analysis accepts `ClientInput` or `{input: ClientInput, project_context: string}` for a guest chat explicitly linked to a project. The context is background for the existing Gemini extraction call and cannot be cited as evidence from the client request. See the [stateless context fixture](../shared/fixtures/stateless-project-analysis.json). See [`backend/README.md`](../backend/README.md) for environment variables and Google OAuth setup.

## Platform persistence

All paths below begin with `/api/v1` and require an authenticated `briefready_session` cookie (returning `401` when signed out). Project queries are strictly scoped to `current_user.id`; unowned or pre-auth `user_id IS NULL` rows return `404` (never `403`). Project and chat endpoints require `DATABASE_URL` and an applied Alembic migration. IDs are UUID strings. Timestamps are ISO 8601 UTC strings. Lists are ordered newest first unless stated otherwise.

| Method | Path | Request | Response |
| --- | --- | --- | --- |
| `GET` / `POST` | `/projects` | `POST`: `{name, description?, client_name?, project_type?, deadline?, shared_context?, context_files?}` | Project list / created `Project` (201) |
| `GET` / `PUT` | `/projects/{project_id}/context` | `PUT`: `{shared_context}` | Shared project context text |
| `GET` | `/projects/{project_id}/knowledge` | — | Aggregated confirmed requirements, unresolved requirements, open questions, and the latest brief across chats |
| `GET` / `PATCH` / `DELETE` | `/projects/{project_id}` | `PATCH`: `{name?, description?, client_name?, project_type?, deadline?, shared_context?, context_files?}` | Project / updated Project / 204 |
| `GET` / `POST` | `/projects/{project_id}/chats` | `POST`: `{title}` | Chat list / created `Chat` (201) |
| `GET` | `/chats` | — | All chats owned by the signed-in user, including standalone chats, newest activity first |
| `GET` / `PATCH` / `DELETE` | `/projects/{project_id}/chats/{chat_id}` | `PATCH`: `{title}` | Chat / updated Chat / 204 |
| `GET` | `/projects/{project_id}/chats/{chat_id}/messages` | — | Original client messages in creation order |
| `POST` | `/analyses/quick` | `{project_id?, chat_id?, input: ClientInput, request_token}` | Creates a chat when `chat_id` is absent; `project_id: null` creates a standalone chat and never creates a project. Runs analysis, persists brief v1, returns `{project_id: string | null, chat_id, created_project: false, created_chat, run}` (201). Idempotent per `(user_id, request_token)` within 24h. |
| `GET` / `POST` | `/projects/{project_id}/chats/{chat_id}/analyses` | `POST`: `ClientInput` | Analysis summaries / created `AnalysisRun` (201) |
| `GET` | `/projects/{project_id}/chats/{chat_id}/analyses/{run_id}` | — | Saved `AnalysisRun` with `AnalysisResponse` |
| `GET` / `POST` | `/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/brief-versions` | `POST`: `{content, base_version}` | Brief versions / created `BriefVersion` (201) |

`Project` has `id`, `name`, `description`, `client_name` (nullable), `project_type` (`software`, `hardware`, `unknown`, `other`; default `unknown`), `deadline` (nullable ISO calendar date), `shared_context`, `context_files` (file name and byte size), `created_at`, and `updated_at`. The project workspace reads TXT, Markdown and CSV context files as text and sends them in `shared_context` with file metadata. Project updates can change both fields atomically. The existing 20,000 character context limit applies. The API stores context text and metadata, not original file bytes; PDF and DOCX ingestion are not supported. See [project creation fixture](../shared/fixtures/project-create.json). `Chat` has `id`, nullable `project_id`, an internal `user_id` owner, `title`, and timestamps. See the [standalone chat fixture](../shared/fixtures/standalone-chat.json). Standalone chat routes use `standalone` in the existing `{project_id}` path segment; authorization checks its direct chat owner. `AnalysisRun` has `id`, `chat_id`, `source_message_id`, `created_at`, and `response` (`AnalysisResponse`). The analysis list returns `id`, `chat_id`, `source_message_id`, `created_at`, and `input_preview`. `BriefVersion` has `id`, `analysis_run_id`, `version`, `content`, `created_at`.

Submitting an analysis stores the unchanged client text as a message, the input and structured response as an analysis run, and brief version 1. Saving an edit always inserts a new immutable version. `base_version` must equal the latest saved version; otherwise the API returns 409 and leaves all versions unchanged. Deleting a project deletes its chats and their saved history; deleting a chat deletes its messages, analyses, and brief versions.

Errors use `{"error":{"code":"bad_request|unauthorized|forbidden|not_found|conflict|validation_error|rate_limited|service_unavailable|internal_error","message":"..."}}`. Request validation errors (422) also include `details` with field and message. A missing database configuration returns 503. The standalone `/analyze` route remains stateless; use the nested analysis route for persistence.

## Analysis

### `POST /api/v1/analyze`

This route accepts `ClientInput` and returns `AnalysisResponse` without requiring authentication (used by both guest mode and stateless callers). The nested persisted analysis route uses the same orchestration and provider dependency under the signed-in user's project. Both run Gemini, spaCy, and Regex concurrently, validate evidence, compare findings, and ask clarifying questions. The default `ANALYSIS_PROVIDER=mock` makes no network request; set it to `gemini` and provide `GEMINI_API_KEY` to use the live provider. A missing key in live mode returns HTTP 503. Input validation returns HTTP 422 in the common error envelope.

Example request:

```json
{"text":"Build a modern website quickly.","source_id":"client_request","project_type":"software"}
```

The full example response is [`shared/fixtures/analysis-website.json`](../shared/fixtures/analysis-website.json). More sample inputs are in [`shared/fixtures/client-requests.json`](../shared/fixtures/client-requests.json).

### `POST /api/v1/clarifications/message`

Request: `{"questions": ClarificationQuestion[]}`. Response: `{"message": string}`. The route is pure text generation; no email is sent. It accepts any subset of questions a frontend wants to copy, and preserves their order.

The pipeline now fills `tasks` and `stack_candidates` by chaining the TOPSIS, DAG, and MCDA engines into every analysis run. Each engine runs inside its own try/except so a single engine failure degrades the run but preserves the rest of the response. `brief_markdown` includes only Confirmed statements, with unresolved items under “To be confirmed.” A Gemini-only proposal can be Confirmed if its exact quote, requested action, subject, polarity, and statement support are clear. An existing quote alone is insufficient. Extractor silence is not a disagreement. A second Gemini call occurs only when validated findings for the same topic have incompatible explicit values; an explicit client contradiction remains Unclear even if the model selects a side.

`analysis_status` is `complete` or `degraded`. `warnings` gives user-facing reasons for reduced coverage, including mock Gemini, extractor failure, unavailable full spaCy model, or failed reconciliation. Detailed per-extractor diagnostics remain in `extractor_results[].warnings`. Historical response JSON without these two fields remains readable through Pydantic defaults.

## Shared model fields

| Model | Fields | Rules |
| --- | --- | --- |
| `ClientInput` | `text`, `source_id`, `project_type` | Original pasted text; `project_type` is `software`, `other`, or `unknown`. Defaults: `source_id=client_request`, `project_type=unknown`. |
| `RequirementStatus` | `confirmed`, `unclear`, `missing` | Confirmed and unclear items cite original text; missing decisions have no evidence. |
| `SourceEvidence` | `source_id`, `quote`, `start`, `end` | Offset interval is half-open: `[start, end)`. |
| `ExtractedRequirement` | `id`, `category`, `statement`, `status`, `confidence`, `evidence` | Category: `deliverable`, `feature`, `constraint`, `deadline`, `responsibility`, `other`. Confidence is 0–1, expressing confidence in the status decision. |
| `ExtractorResult` | `extractor`, `requirements`, `warnings` | Extractor is `gemini`, `spacy`, or `regex`; raw per-extractor findings may overlap. |
| `ClarificationQuestion` | `id`, `question`, `priority`, `requirement_ids`, `reason`, `ambiguity`, `blocking`, `suggested_format` | Priority 1 is highest; allowed range 1–3. `ambiguity` is `missing`, `unclear`, or `conflict`. `blocking` is true when the answer blocks implementation. `suggested_format` is a free-text hint or `null`. |
| `ActionTask` | `id`, `title`, `description`, `priority`, `depends_on`, `requirement_ids`, `category`, `blocking_clarification_ids`, `explanation` | `depends_on` lists task IDs. Task dependencies should form a DAG. Priority 1 is highest. `category` is `discovery`, `design`, `build`, `integration`, `testing`, `launch`, or `other`. |
| `TechnologyStackCandidate` | `id`, `name`, `rationale`, `score`, `criterion_scores`, `requirement_ids`, `components`, `advantages`, `tradeoffs`, `alternatives`, `compatibility_warnings`, `source` | Score is 0–100 or `null` if unranked. `components` is a list of `{role, name, description}`. `source` is `rule` or `gemini`. Candidates are suggestions, never client facts. |
| `AnalysisResponse` | `analysis_id`, `chat_title`, `analysis_status`, `warnings`, `input`, `requirements`, `extractor_results`, `questions`, `tasks`, `stack_candidates`, `brief_markdown` | `chat_title` is a short summary of the client request generated in the Gemini extraction call, with an offline keyword-based fallback when unavailable. New chats use it after their first analysis. `requirements` contains reconciled findings. Brief prose may assert only confirmed details; unresolved items belong under “To be confirmed.” |

IDs are stable within one response. `requirement_ids` refer to reconciled requirements. `tasks` and `stack_candidates` may be empty; non-software projects generally have no stack candidates. Future analysis code must verify cross-references, evidence text, and acyclic task dependencies before returning a response.

## Next engine contracts (not yet API routes)

Pydantic models in `backend/app/engines/contracts.py` and matching TypeScript types in `frontend/src/types/engines.ts` define the future integration boundary. No ranking, graph, or recommendation algorithm is implemented yet.

| Engine | Input | Output | Key invariant |
| --- | --- | --- | --- |
| Clarification ranking | `ClarificationRankingInput`: questions, requirements, `ClarificationWeights` | `ClarificationRankingResult`: ranked entries (`question_id`, `question`, `rank`, `score`, `criterion_scores`, `weights`, `priority_category`, `explanation`) and optional warnings | TOPSIS weights cover business impact, dependency blocking, urgency, scope ambiguity, and rework risk; all nonnegative and not all zero. Engine normalises them to sum to 1 and never calls Gemini. |
| Actionable brief | `ActionBriefInput`: requirements, candidate tasks, clarification question ids | `ActionBriefResult`: tasks, ordered tasks, graph nodes, graph edges, dependency levels, parallel groups, blocked tasks (with reason and blocking ids), cycle task ids, validation errors | Dependencies use task IDs; do not present a cyclic graph as ordered. Invalid, duplicate and self edges are stripped with a validation error. |
| Technology recommendation | `TechnologyRecommendationInput`: project type, requirements, rule and Gemini candidates, optional team familiarity dict, `TechnologyWeights` | `TechnologyRecommendationResult`: ranked candidates with 0–100 scores, criterion scores, components, advantages, trade-offs, alternatives, and compatibility warnings | Only software projects may contain stack candidates. Weights cover dev speed, deployment simplicity, scalability, cost efficiency, maintainability, and team familiarity. Engine normalises weights, dedupes stacks, and never calls Gemini. |

Engines normalize configured weights before scoring. Their eventual route or pipeline adapters should map outputs to existing `AnalysisResponse.questions`, `.tasks`, and `.stack_candidates` without changing confirmed evidence. See `backend/app/engines/README.md` for the intended pure function signatures. Shared project context is specified separately in `docs/PROJECT_CONTEXT.md`.

## Project metadata refinement

The current creation UI sends only `name` and optional `client_name`; the API continues to accept the older optional creation fields. `project_type` defaults internally to `unknown`, which the UI displays as Not specified. `deadline` and `client_name` may be null. `ProjectRead.metadata_state` records inferred field provenance (`source`, `quote`, `run_id`) and any conflicting `suggestion`. A project PATCH can include `rejected_metadata`, an array of `client_name`, `project_type`, or `deadline`, to dismiss suggestions and prevent that field from being repopulated by later analysis. PATCHing a metadata field, including clearing it, marks it as manually controlled. The project workspace's context files remain separate from files attached to a new client request.
