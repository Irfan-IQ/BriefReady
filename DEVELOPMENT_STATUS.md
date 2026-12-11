# BriefReady development status

Updated 2026-12-11. This document separates implemented behavior from the next engines and from checks that require external services.

## Round 2 backend — Phase 1 audit (2026-12-11)

Baseline test suite: `pytest -q` → 32 passed on Python 3.15.2 with a fresh `.venv`.

Already implemented and verified:

- `backend/app/analysis/pipeline.py` runs Gemini, spaCy, and Regex concurrently, validates evidence spans, reconciles only real conflicts, adds context-aware Missing decisions, and emits `AnalysisResponse` with a Confirmed / Unclear / Missing classification and a draft brief.
- `backend/app/analysis/support.py` keeps Gemini-only findings Confirmed only when a quote clearly supports subject, action, polarity, and wording; genuine contradictions remain Unclear; reconciliation never invents client decisions.
- `backend/app/analysis/questions.py` deduplicates and prioritises questions; conflict questions come from the second Gemini pass when available.
- `backend/app/dependencies.py` selects mock or live Gemini for both the standalone and persisted analysis routes. Live provider failures return 503 through the shared error envelope.
- `backend/app/models.py` + Alembic revision `0001_initial_platform` cover projects, chats, messages, analysis runs, immutable brief versions. `backend/app/routes/platform.py` exposes project / chat / analysis / brief-version CRUD with 409 on stale `base_version`.
- `backend/app/engines/contracts.py` declares the next-engine input/output shapes with weight-vector validation.

Missing for Round 2 and queued for later phases:

- Engine algorithms: no TOPSIS, DAG/Kahn, or MCDA implementation yet; `tasks` and `stack_candidates` are returned empty.
- Clarification questions carry no `reason`, `blocking`, or `suggested_format` metadata; the `priority` field is heuristic rather than TOPSIS-derived.
- No task extraction from confirmed requirements; no dependency metadata; no blocked-task reporting.
- No shared project context table or endpoint; the latest brief is not marked approved; cross-run requirement identity is not tracked.
- No rerank endpoints for TOPSIS or MCDA; no documented frontend handover or Round 2 report.
- No real PostgreSQL migration applied; no live Gemini smoke test executed (both deliberate per scope).

Bugs or regressions found during the audit: none; no fixes needed to stabilise the baseline.

## Round 2 backend — Phase 2 hybrid extraction (2026-12-11)

Pipeline already runs Gemini, spaCy, and Regex in parallel, validates evidence, supports a conditional second Gemini pass that can either keep a conflict Unclear or prefer a supported interpretation, and never fabricates Missing evidence. Phase 2 kept that behaviour and extended context-aware Missing detection to the categories named in the Round 2 prompt:

- Added Missing decisions for budget and acceptance criteria whenever a software-like request mentions a website, app, platform, system, or product without stating money or a definition of done. Matching clarification questions are emitted at TOPSIS-ready priorities (budget at 1, acceptance criteria at 2).
- Added regression tests covering the new Missing paths and confirming that explicit budget or launch-criteria wording suppresses them.

`pytest -q` now runs 35 tests (previous 32 plus 3 new), all passing.

## Round 2 backend — Phase 3 clarification questions (2026-12-11)

- `ClarificationQuestion` now carries `reason`, `ambiguity` (`missing` / `unclear` / `conflict`), `blocking`, and optional `suggested_format` alongside the existing id, text, priority, and requirement ids. The matching TypeScript type in `frontend/src/types/api.ts` and the contract table in `docs/API_CONTRACTS.md` were updated together.
- Question generation uses a small per-case template table in `backend/app/analysis/questions.py`; blocking questions are sorted before non-blocking ones within a priority level, and duplicate questions still merge their requirement ids.
- A copy-ready clarification message builder (`build_clarification_message`) and a stateless `POST /api/v1/clarifications/message` route are available for the frontend to produce a message without any email transport.
- Added 7 new tests covering reason / blocking / suggested-format metadata, confirmed-requirement filtering, deduplication, conflict ambiguity flag, the copy-ready builder, the HTTP route, and the empty-list friendly message. `pytest -q` runs 42 tests.

## Round 2 backend — Phase 4 TOPSIS clarification prioritisation (2026-12-11)

- `ClarificationWeights` now carries five criteria: business impact, dependency blocking, urgency, scope ambiguity, rework risk. Weights are normalised to sum to 1 inside the engine, so the Pydantic bounds `[0, 1]` act only as sanity limits per axis.
- `backend/app/engines/clarifications.py` implements a deterministic TOPSIS engine (no Gemini call): per-criterion scoring rubric, vector normalisation, weight application, positive and negative ideal solutions, Euclidean distance, relative closeness, ranking with ties broken by the original question priority then by input order. Edge cases handled: empty list, single question, constant columns (warning), identical scores (warning).
- Results include the question id and text, 0–1 TOPSIS score, criterion scores, normalised weights used, `priority_category` (`high` / `medium` / `low`), and a short explanation naming the top contributing criteria.
- A separate `rerank_clarifications` entry point accepts existing questions, requirements, and a new `ClarificationWeights` vector; it returns the updated ranking without touching extractors or Gemini.
- Routes added: `POST /api/v1/clarifications/rank` for stateless use, and `POST /api/v1/projects/{p}/chats/{c}/analyses/{r}/clarifications/rank` for a saved analysis run (reuses the saved questions and requirements and respects urgency hints from the stored client text).
- Added `backend/tests/test_clarifications.py` with 9 deterministic unit tests covering empty, single, ordering, zero-variance column, identical score, reranking, invalid weights, the HTTP route, and the shape of the ranked payload. `pytest -q` runs 51 tests.

## Round 2 backend — Phase 5 actionable brief engine (2026-12-11)

- `ActionTask` gained `category`, `blocking_clarification_ids`, and `explanation` fields (mirrored in `frontend/src/types/api.ts`). Generated implementation tasks are labelled as recommendations rather than client-confirmed facts.
- `backend/app/engines/action_brief.py` implements rule-based task extraction from Confirmed requirements using a small template catalogue, plus a full DAG/Kahn's topological sort with deterministic ordering (ties broken by task priority then input order).
- Dependency validation strips self-dependencies, duplicate edges, and references to unknown task ids, all reported as `validation_errors`. Cycles are detected and never silently flattened; cyclic nodes are returned under `cycle_task_ids` and marked blocked.
- Blocked status propagates: a task is blocked when it owns unresolved requirement ids, carries `blocking_clarification_ids`, or depends on any blocked task; each `BlockedTask` entry records the reason and the specific blocking ids.
- Results include graph nodes with dependency levels, edges, parallel execution groups, ordered tasks, blocked tasks, cycle ids, and validation errors — enough for a frontend to render the dependency graph without implementing any graph algorithm itself.
- Routes added: `POST /api/v1/action-brief` for stateless use and `GET /api/v1/projects/{p}/chats/{c}/analyses/{r}/action-brief` for a saved run; the per-run route forwards saved requirements and blocking question ids and never calls Gemini.
- Added `backend/tests/test_action_brief.py` with 9 deterministic tests covering linear, branching, disconnected, cyclic, invalid, self-dependency, blocked-propagation, rule-based extraction, and the HTTP route. `pytest -q` runs 60 tests.

## Round 2 backend — Phase 6 technology recommendation engine (2026-12-11)

- `TechnologyStackCandidate` now carries structured `components` (role + name + description), `advantages`, `tradeoffs`, `alternatives`, `compatibility_warnings`, and `source` (`rule` or `gemini`). TypeScript and `docs/API_CONTRACTS.md` updated to match.
- `TechnologyWeights` expanded to six MCDA criteria: dev speed, deployment simplicity, scalability, cost efficiency, maintainability, team familiarity.
- `backend/app/engines/technology.py` ships a documented technology catalogue (frontend, backend, database, auth, deployment, realtime, storage, ai), a set of rule-based stack recipes, candidate validation (dedup by component signature, incompatibility checks), and a weighted MCDA ranker. Scores are stated as suitability estimates per the rubric, not benchmarks.
- Caller-supplied `team_familiarity` (name → 0..1) overrides the default 0.5 placeholder for that criterion, so Gemini never has to be re-called to reflect team skill.
- A separate `rerank_candidates` entry point accepts existing candidates and a new weight vector; reranking never generates new candidates nor calls Gemini.
- Routes added: `POST /api/v1/technology/rank` (stateless, accepts rule/Gemini candidates or generates rule candidates from requirements) and `POST /api/v1/projects/{p}/chats/{c}/analyses/{r}/technology/rank` (uses the saved run's stored candidates when present, otherwise regenerates from saved requirements).
- Added `backend/tests/test_technology.py` with 8 tests covering the non-software guard, rule matching, dedup, invalid weights, weight-driven reranking, team familiarity override, ranked-shape assertions, and the HTTP route. `pytest -q` runs 68 tests.

## Round 2 backend — Phase 7 project workspace (2026-12-11)

- `Project` gained a `shared_context` text column (Alembic revision `0002_project_shared_context`) and `GET` / `PUT /api/v1/projects/{id}/context` endpoints. The frontend can store a short note describing the project without sending it to Gemini on every analysis.
- `GET /api/v1/projects/{id}/knowledge` aggregates across chats: previously confirmed requirements (most recent occurrence wins), unresolved requirements, open clarification questions, latest brief markdown, and the shared context.
- `backend/app/analysis/context.py` adds `build_knowledge` and `merge_with_knowledge`. A new analysis inside a project still runs the extractor only on the new message (so offsets stay valid), then carries previously confirmed requirements forward as Missing entries with a "Previously confirmed: … please reconfirm" statement and no evidence span. Conflicting new confirmations trigger a warning naming both statements. Nothing is silently removed or overwritten.
- Added a platform integration test (`test_project_context_and_knowledge_endpoints`) covering context CRUD, knowledge aggregation, carry-over across chats, and the warning path. `pytest -q` runs 69 tests.

## Round 2 backend — Phase 8 integration (2026-12-11)

- `backend/app/analysis/pipeline.py` now chains all Round 2 engines into every analysis run: hybrid extraction → comparison → reconciliation → classification → brief → TOPSIS clarification ranking → DAG-based action brief → MCDA technology recommendations (software projects only). The response's `tasks` and `stack_candidates` are no longer empty.
- Every engine call is isolated in a try/except; an engine failure records a warning on the run and does not destroy the rest of the response. Clarification `priority` is now the TOPSIS category (1 = high, 2 = medium, 3 = low) and questions are sorted by priority then blocking status so the top of the list is always actionable.
- Per-run `GET` for the action brief forwards the saved tasks as `candidate_tasks`, so retrieving an existing plan never regenerates tasks or calls Gemini. The clarification and technology rerank routes already accepted a new weight vector without touching extractors.
- Added two pipeline integration tests covering software (tasks + stack candidates present) and non-software (stack candidates empty) paths. `pytest -q` runs 71 tests.

## Round 2 backend — Phase 9 testing and handover (2026-12-11)

- Final backend test suite: `backend/.venv/bin/python -m pytest -q` → 71 passed. No live Gemini call, no live PostgreSQL connection required.
- Generated fixtures: [`shared/fixtures/analysis-full-pipeline.json`](shared/fixtures/analysis-full-pipeline.json) (end-to-end `AnalysisResponse` from the mock pipeline), [`shared/fixtures/clarifications-rank.json`](shared/fixtures/clarifications-rank.json), [`shared/fixtures/action-brief.json`](shared/fixtures/action-brief.json), [`shared/fixtures/technology-rank.json`](shared/fixtures/technology-rank.json).
- Updated [`docs/API_CONTRACTS.md`](docs/API_CONTRACTS.md) to cover every new Round 2 route and schema change and saved the running OpenAPI spec at [`docs/openapi.json`](docs/openapi.json).
- Wrote [`docs/FRONTEND_HANDOVER.md`](docs/FRONTEND_HANDOVER.md) with endpoint inventory, request / response schemas, UI states, integration order, and run-with-mock / run-with-live instructions.
- Produced the final [`ROUND_2_BACKEND_REPORT.md`](ROUND_2_BACKEND_REPORT.md) summarising each phase, completed features, partial work, remaining blockers, test results, schema changes, env vars, local setup, and the explicit confirmation that Round 3 features and Gmail were not implemented.

## 1. Implemented features

- Pasted plain-text normalization retains original wording and offsets. Gemini, spaCy, and Regex extractors run concurrently; evidence is checked against the original request; aligned findings become Confirmed, Unclear, or Missing. Clarification questions and a draft brief are produced.
- A shared provider dependency configures both `POST /api/v1/analyze` and the nested persisted analysis route. Mock Gemini is the default; both routes use the same `analyze()` orchestration.
- `AnalysisResponse.analysis_status` and `warnings` disclose mock or failed extraction and reduced spaCy capability. Historical saved JSON without these fields still parses through Pydantic defaults.
- PostgreSQL-ready SQLAlchemy models and Alembic revision `0001_initial_platform` cover projects, chats, messages, analysis runs, and immutable brief versions. Project/chat CRUD and saved analysis/brief endpoints are active.
- React workspace supports project/chat selection, request submission, source evidence review, grouped requirements, questions, editable brief, copy, and version history. Local mock mode uses browser storage; real mode uses the FastAPI paths.
- Future engine data contracts exist in `backend/app/engines/contracts.py` and `frontend/src/types/engines.ts`; their algorithms and routes do not exist yet.

## 2. Issues found and fixed in this integration

- Removed duplicate Gemini provider selection from the standalone and persisted routes.
- Gemini-only findings can now be Confirmed when the exact quote clearly supports their subject, action, polarity, and wording. A mere matching quote does not suffice; unsupported interpretations stay Unclear or are rejected when they contradict the quote.
- Improved topic/value normalization and exact-quote deduplication. Comparison distinguishes explicit client contradictions from extractor interpretation disagreements. Reconciliation may correct an interpretation only when a selected quote passes support checks; it cannot erase a genuine client contradiction.
- Added context-specific Missing decisions for page scope, intended users, online ordering/payment, and booking rules. Clarification questions are tailored and duplicate wording is merged.
- Extractor failures, mock Gemini, reduced spaCy mode, and reconciliation failures now mark a run degraded instead of leaving it apparently complete.
- Verified real frontend API paths against a running FastAPI server and compared standalone and persisted responses for the same input.

## 3. Remaining limitations

- Semantic support checks and topic alignment are conservative rules, not full entailment. Unusual paraphrases may remain separate or Unclear; human review is still needed before relying on a brief.
- If Gemini supplies a repeated quote without offsets, the evidence validator uses its first occurrence; deterministic extractors retain their own source spans. A later model contract should request source offsets for repeated wording.
- Without `en_core_web_sm`, spaCy uses its token fallback. No model download was performed.
- Live Gemini extraction was not called. The configured `gemini-3.8-flash` model is listed in [Google's Gemini documentation](https://ai.google.dev/gemini-api/docs/get-started); the installed SDK accepted the Pydantic structured-output configuration locally. Availability, quota, latency, and actual live output still need a credentialed smoke test.
- A PostgreSQL listener was reachable on `127.0.0.1:5432`, but no `DATABASE_URL` or password was configured; an unauthenticated connection was refused. Alembic generated PostgreSQL upgrade SQL, while integration persistence was verified with SQLite. Apply the migration to an authenticated PostgreSQL database before deployment.
- The browser UI was typechecked, built, and served, and its API adapter was exercised over HTTP; interactive browser clicks and accessibility were not automated.
- There is no approved-brief marker, project context builder, cross-run requirement identity, or change-event table. The latest saved brief is not automatically an approved brief.
- Authentication and authorization remain undecided. The current project endpoints should not be exposed to untrusted users as a shared production service without access control.

## 4. Tests actually executed

| Check | Result |
| --- | --- |
| `backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` | 32 passed; original 21 remain passing. |
| `npm.cmd install --offline` in `frontend/` | Up to date; dependencies available. |
| `npm.cmd run typecheck`, `npm.cmd run lint`, `npm.cmd run build` | Passed. |
| `npm.cmd run test:mock` | Passed project → chat → fixture analysis → brief version workflow. |
| `npm.cmd run test:real-api` against FastAPI on port 8001 with mock Gemini and a temporary SQLite database | Passed real HTTP project → chat → analysis → saved version workflow; standalone and persisted analysis findings matched. Temporary database removed afterward. |
| `python -m alembic upgrade head --sql` with a PostgreSQL URL | Generated `0001_initial_platform` upgrade SQL successfully; no database connection made. |
| Installed Gemini SDK configuration construction | Accepted model configuration and Pydantic response schema locally; no live API request. |

Not executed: an authenticated PostgreSQL migration, live Gemini request, or automated browser interaction test.

## 5. Current API endpoints

All paths begin with `/api/v1`.

| Methods | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Health without database or AI calls. |
| `POST` | `/analyze` | Stateless analysis. |
| `GET`, `POST` | `/projects` | List/create projects. |
| `GET`, `PATCH`, `DELETE` | `/projects/{project_id}` | Read/update/delete project. |
| `GET`, `POST` | `/projects/{project_id}/chats` | List/create chats. |
| `GET`, `PATCH`, `DELETE` | `/projects/{project_id}/chats/{chat_id}` | Read/update/delete chat. |
| `GET` | `/projects/{project_id}/chats/{chat_id}/messages` | Original client messages. |
| `GET`, `POST` | `/projects/{project_id}/chats/{chat_id}/analyses` | List/persist analysis runs. |
| `GET` | `/projects/{project_id}/chats/{chat_id}/analyses/{run_id}` | Retrieve saved analysis. |
| `GET`, `POST` | `/projects/{project_id}/chats/{chat_id}/analyses/{run_id}/brief-versions` | List/append brief versions. |

See `docs/API_CONTRACTS.md` for request and response details.

## 6. Remaining Round 2 work

- Implement and validate TOPSIS question ranking, action task DAG and dependency ordering, and software-only weighted technology recommendations behind the defined engine contracts.
- Integrate those engine outputs into `AnalysisResponse` without converting assumptions into confirmed requirements.
- Add explicit brief approval, compact shared project context selection, and cross-run requirement change tracking as designed in `docs/PROJECT_CONTEXT.md`.
- Test the production PostgreSQL migration and connected browser workflow; run an authorized, low-volume live Gemini smoke test if live AI is required for the demonstration.
- Gather usability, accessibility, and reliability evidence for the working MVP. Keep Gmail, OAuth, Whisper, and document ingestion out of this phase.

## 7–8. Recommended parallel allocation and exact ownership

| Agent | Owns | Deliverable | Avoid editing |
| --- | --- | --- | --- |
| A: clarification and action brief | `backend/app/engines/clarifications.py`, `backend/app/engines/action_brief.py`, `backend/tests/test_clarifications.py`, `backend/tests/test_action_brief.py` | TOPSIS ranking with explanations; DAG ordering, cycle detection, and blocked tasks using `contracts.py`. | `backend/app/analysis/`, shared schemas, routes, frontend, migrations. |
| B: technology recommendation | `backend/app/engines/technology.py`, `backend/tests/test_technology.py` | Rule and Gemini candidate merge, weighted MCDA ranking, software-only guard, transparent scores. | Agent A files, `backend/app/analysis/`, shared schemas, routes, frontend, migrations. |
| Integrator after both branches | `backend/app/analysis/pipeline.py`, `backend/app/routes/platform.py`, `backend/app/schemas.py`, `frontend/src/types/api.ts`, `docs/API_CONTRACTS.md`, integration tests | Wire engine results, preserve contract compatibility, review evidence and end-to-end behavior. | Agent-owned algorithms while they are in progress. |

Both agents should request shared contract changes from the integrator before editing `backend/app/engines/contracts.py` or `frontend/src/types/engines.ts`. They can work in separate worktrees or branches to avoid test file conflicts.

## 9. Run the real backend and frontend with mock Gemini

1. Create a PostgreSQL database named `briefready`. From `backend/`, copy `.env.example` to `.env`, set `DATABASE_URL` to that database, keep `ANALYSIS_PROVIDER=mock`, install `requirements-dev.txt`, run `alembic upgrade head`, then run `uvicorn app.main:app --reload`.
2. From `frontend/`, run `npm install`, copy `.env.example` to `.env`, set `VITE_USE_MOCK_API=false` and `VITE_API_BASE_URL=http://localhost:8000`, then run `npm run dev`.
3. Open `http://localhost:5173`, create a project and chat, submit a request, review evidence and warnings, edit the brief, and save a new version. No Gemini key is needed in mock mode. For an adapter-only HTTP check against the running backend, set `BRIEFREADY_TEST_API_URL=http://127.0.0.1:8000` and run `npm run test:real-api` from `frontend/`.

Human intervention is needed for an authenticated PostgreSQL connection string and, only if live AI must be demonstrated, a Gemini credential. Neither is required for the next two algorithm agents to begin.
