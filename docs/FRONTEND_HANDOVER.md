# Frontend handover — Round 2 backend

This document is the single source of truth for the frontend team once Round 2 backend work lands. It inventories every endpoint, response shape, loading / success / empty / error states, and gives example payloads lifted from the running backend. Fixtures referenced below live under [`shared/fixtures/`](../shared/fixtures). A complete OpenAPI spec is at [`docs/openapi.json`](openapi.json).

Keep `frontend/src/types/api.ts` in sync with `backend/app/schemas.py` and `backend/app/engines/contracts.py`. Every JSON key is `snake_case`. Evidence offsets are zero-based half-open intervals into `ClientInput.text`.

## Gmail connector handover

The optional Gmail backend is documented in [GMAIL_INTEGRATION.md](GMAIL_INTEGRATION.md), with TypeScript contracts in `frontend/src/types/gmail.ts` and JSON examples in `shared/fixtures/gmail/`. It adds `/api/v1/gmail/connect`, `/callback`, `/status`, `/account`, `/disconnect`, `/messages`, `/messages/{id}`, `/threads/{id}`, `/imports`, `/replies/preview`, `/drafts`, and `/drafts/{id}`. `GET /messages` returns metadata only; detail and thread fetch the body on demand. `POST /imports` returns the standard saved analysis plus Gmail source ranges. Repeated import returns the existing run unless `reanalyze:true`; this creates a new run without a duplicate client message. Draft creation requires an explicit user action and stable idempotency key; the API never sends email.

Use `credentials: 'include'` for Gmail requests and for standard project/chat/analysis requests on Gmail-imported projects. The connector has an HttpOnly session cookie rather than app login. Display disconnected, loading, empty, and error states as described in the integration document. After `POST /connect`, navigate the browser to `authorization_url`; the callback returns to the configured frontend origin with `?gmail=connected` or `?gmail=denied`, then refresh `/status`. The frontend can edit `ReplyPreview.body` before calling `/drafts`, but must preserve recipient, subject, source ID, and thread ID. Do not show a Send action; Gmail is where the user reviews and sends the draft.

## 1. Endpoint inventory

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/health` | Liveness probe. No DB or AI call. |
| POST | `/api/v1/analyze` | Stateless single analysis (extraction + engines). |
| POST | `/api/v1/clarifications/message` | Build a copy-ready clarification message. |
| POST | `/api/v1/clarifications/rank` | TOPSIS rank a list of questions. |
| POST | `/api/v1/action-brief` | DAG action brief from requirements or supplied tasks. |
| POST | `/api/v1/technology/rank` | MCDA-rank stack candidates (software projects only). |
| GET / POST | `/api/v1/projects` | List / create projects. |
| GET / PATCH / DELETE | `/api/v1/projects/{project_id}` | Read / update / delete a project. |
| GET / PUT | `/api/v1/projects/{project_id}/context` | Read / set shared project context text. |
| GET | `/api/v1/projects/{project_id}/knowledge` | Aggregated confirmed / unresolved requirements, open questions, latest brief. |
| GET / POST | `/api/v1/projects/{project_id}/chats` | List / create chats in a project. |
| GET / PATCH / DELETE | `/api/v1/projects/{project_id}/chats/{chat_id}` | Read / update / delete a chat. |
| GET | `/api/v1/projects/{project_id}/chats/{chat_id}/messages` | Client messages in creation order. |
| GET / POST | `/api/v1/projects/{project_id}/chats/{chat_id}/analyses` | List / create analysis runs. |
| GET | `/api/v1/projects/{project_id}/chats/{chat_id}/analyses/{run_id}` | Retrieve a saved analysis (no Gemini call). |
| POST | `/api/v1/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/clarifications/rank` | Rerank saved questions with new weights. |
| GET | `/api/v1/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/action-brief` | DAG action brief for a saved run (reuses saved tasks). |
| POST | `/api/v1/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/technology/rank` | Rerank saved stack candidates with new weights. |
| GET / POST | `/api/v1/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/brief-versions` | List / append immutable brief versions. |

## 2. Shared schemas

All shapes come from `backend/app/schemas.py` (runtime validator) and `frontend/src/types/api.ts` (mirror). The shortest overview:

```ts
type RequirementStatus = 'confirmed' | 'unclear' | 'missing'
type RequirementCategory = 'deliverable' | 'feature' | 'constraint' | 'deadline' | 'responsibility' | 'other'

interface ExtractedRequirement {
  id: string
  category: RequirementCategory
  statement: string
  status: RequirementStatus
  confidence: number        // 0..1
  evidence: SourceEvidence[] // empty when status === 'missing'
}

interface ClarificationQuestion {
  id: string
  question: string
  priority: 1 | 2 | 3
  requirement_ids: string[]
  reason: string
  ambiguity: 'missing' | 'unclear' | 'conflict'
  blocking: boolean
  suggested_format: string | null
}

interface ActionTask {
  id: string
  title: string
  description: string
  priority: 1 | 2 | 3
  depends_on: string[]
  requirement_ids: string[]
  category: 'discovery' | 'design' | 'build' | 'integration' | 'testing' | 'launch' | 'other'
  blocking_clarification_ids: string[]
  explanation: string
}

interface TechnologyStackCandidate {
  id: string
  name: string
  rationale: string
  score: number | null
  criterion_scores: Record<string, number>
  requirement_ids: string[]
  components: { role: TechnologyRole; name: string; description: string }[]
  advantages: string[]
  tradeoffs: string[]
  alternatives: string[]
  compatibility_warnings: string[]
  source: 'rule' | 'gemini'
}
```

`AnalysisResponse` bundles `requirements`, `extractor_results`, `questions`, `tasks`, `stack_candidates`, and `brief_markdown`. Every analysis run already includes these fields; the frontend never has to fan out to the ranking endpoints just to populate the first screen.

## 3. UI states per surface

- Loading: all `POST /analyze` and `POST /analyses` calls can take a few seconds under live Gemini. Show a spinner; mock mode responds in <1 s.
- Success: `analysis_status === 'complete'`. Render as usual.
- Degraded: `analysis_status === 'degraded'`. Render as usual but surface `warnings[]` prominently; this covers mock Gemini, extractor failure, reduced spaCy, failed reconciliation, engine failures, and project carry-over.
- Empty: `requirements === []` means the extractor returned nothing — show the degraded warnings and keep the input visible. `questions === []` means every requirement is Confirmed; show a success state. `tasks === []` and `stack_candidates === []` are valid for non-software projects; the pipeline leaves them empty intentionally.
- Error: a `{ error: { code, message, details? } }` envelope with HTTP 4xx or 5xx. `validation_error` (422) and `conflict` (409, stale `base_version`) are user-correctable; `service_unavailable` (503) means the DB or Gemini key is missing and needs ops.

## 4. Endpoint examples

Each example is a request body followed by the shape of the response. Full fixtures are under `shared/fixtures/`.

### `POST /api/v1/analyze`

Request:

```json
{"text": "Build a website with online ordering by March 15, 2027. Budget is $5,000.", "project_type": "software"}
```

Response: [`shared/fixtures/analysis-full-pipeline.json`](../shared/fixtures/analysis-full-pipeline.json). Top-level keys: `analysis_id`, `chat_title`, `analysis_status`, `warnings`, `input`, `requirements`, `extractor_results`, `questions`, `tasks`, `stack_candidates`, `brief_markdown`.

### `POST /api/v1/clarifications/message`

Request: `{"questions": ClarificationQuestion[]}`. Response: `{"message": string}`.

### `POST /api/v1/clarifications/rank`

Request: `{"questions": ClarificationQuestion[], "requirements"?: ExtractedRequirement[], "weights"?: ClarificationWeights}`. Response: [`shared/fixtures/clarifications-rank.json`](../shared/fixtures/clarifications-rank.json). Each ranked entry has `question_id`, `question`, `rank`, `score` (0..1), `criterion_scores`, `weights`, `priority_category` (`high`/`medium`/`low`), `explanation`.

### `POST /api/v1/action-brief`

Request: `{"requirements"?: ExtractedRequirement[], "candidate_tasks"?: ActionTask[], "clarification_question_ids"?: string[]}`. Response: [`shared/fixtures/action-brief.json`](../shared/fixtures/action-brief.json). Top-level: `tasks`, `ordered_tasks`, `nodes` (`id`, `title`, `level`, `category`, `blocked`), `edges` (`source`, `target`), `dependency_levels`, `parallel_groups`, `blocked_tasks` (each with `reason`, `blocking_requirement_ids`, `blocking_clarification_ids`, `blocking_task_ids`), `cycle_task_ids`, `validation_errors`.

### `POST /api/v1/technology/rank`

Request: `{"project_type": "software", "requirements"?: ExtractedRequirement[], "rule_candidates"?: TechnologyStackCandidate[], "gemini_candidates"?: TechnologyStackCandidate[], "weights"?: TechnologyWeights, "team_familiarity"?: Record<string, number>}`. Response: [`shared/fixtures/technology-rank.json`](../shared/fixtures/technology-rank.json). Sorted by `score` desc.

### Project context + knowledge

- `GET /api/v1/projects/{id}/context` → `{ project_id, shared_context }`.
- `PUT /api/v1/projects/{id}/context` → same, with the updated text.
- `GET /api/v1/projects/{id}/knowledge` → `{ project_id, shared_context, confirmed_requirements, unresolved_requirements, open_questions, latest_brief_markdown }`. Use this to populate a sidebar of settled decisions across chats.

## 5. Running the backend with mock Gemini

1. Install Python 3.12+ and PostgreSQL (SQLite works for local dev).
2. `cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`.
3. Copy `.env.example` to `.env`; keep `ANALYSIS_PROVIDER=mock`; set `DATABASE_URL` to `sqlite:///./briefready.db` for local work or to a Postgres URL in production.
4. `.venv/bin/alembic upgrade head` (applies `0001_initial_platform` and `0002_project_shared_context`).
5. `.venv/bin/uvicorn app.main:app --reload --port 8000`.
6. In another terminal: `cd frontend && npm install && npm run dev`. Set `VITE_USE_MOCK_API=false` and `VITE_API_BASE_URL=http://localhost:8000` in `frontend/.env`.

## 6. Running with live Gemini

- Set `ANALYSIS_PROVIDER=gemini` and `GEMINI_API_KEY=<key>` in `backend/.env`.
- `GEMINI_MODEL` defaults to `gemini-3.8-flash`; override to swap models.
- With a missing or invalid key, the standalone and persisted analysis routes return `503 service_unavailable`.
- Mock mode still powers every test; no test makes a live Gemini call.

## 7. Recommended frontend integration order

1. Wire the `GET /health` probe to show the service status badge.
2. Replace mock fixtures with `POST /analyze` and `POST /projects/{p}/chats/{c}/analyses`. Both return the full `AnalysisResponse` already carrying `questions`, `tasks`, and `stack_candidates`.
3. Build the clarification panel from `response.questions`; power the "Send to client" button by calling `POST /clarifications/message` with the selected questions. Show priority badges from TOPSIS via `response.questions[*].priority`.
4. Build the action-plan view from `response.tasks`. Use `GET /analyses/{run_id}/action-brief` for the graph (nodes, edges, parallel groups).
5. Build the stack view from `response.stack_candidates`. Hide it for non-software projects.
6. Add a "Rerank" control in the clarification and stack panels; wire them to the per-run rerank endpoints — these never call Gemini.
7. Add the project context editor and knowledge sidebar once the single-chat flow is stable.
