# Round 2 backend report

Date: 2026-12-11. Scope delivered: audit, hybrid extraction, clarification generation, TOPSIS clarification prioritisation, DAG action brief, MCDA technology recommendations, shared project workspace, engine integration, tests, and handover.

Explicitly NOT implemented: Gmail / Gmail OAuth, Whisper / audio transcription, PDF / DOCX / HTML ingestion, universal input conversion, advanced requirement comparison graphs, advanced scope-creep detection, timeline visualisations, OCR, vector databases / advanced RAG. These are deferred to Round 3.

## 1. Phase checklist

- [x] Phase 1 — Audit and stabilise existing backend.
- [x] Phase 2 — Complete hybrid requirement extraction pipeline.
- [x] Phase 3 — Complete clarification question generation.
- [x] Phase 4 — Implement TOPSIS clarification prioritisation.
- [x] Phase 5 — Implement actionable brief engine using DAG and Kahn's algorithm.
- [x] Phase 6 — Implement technology stack recommendation engine (MCDA).
- [x] Phase 7 — Complete intelligent project workspace (shared context + knowledge).
- [x] Phase 8 — Integrate all Round 2 backend engines into the pipeline.
- [x] Phase 9 — Complete testing and frontend handover.

## 2. Completed features

- Hybrid extraction: Gemini + spaCy + Regex, concurrent, with evidence validation, support checks, comparison, conditional reconciliation, Confirmed / Unclear / Missing classification, and context-specific Missing decisions including deadline, deliverables, content ownership, pages, intended users, ordering & payment, booking rules, budget, and acceptance criteria.
- Clarification questions: template-driven generation with stable id, text, requirement ids, reason, ambiguity (`missing` / `unclear` / `conflict`), blocking flag, and suggested response format. Copy-ready message builder and `/api/v1/clarifications/message` route.
- TOPSIS clarification engine: deterministic, no Gemini call. Five criteria (business impact, dependency blocking, urgency, scope ambiguity, rework risk). Handles empty / single / identical / zero-variance / tie cases. Returns criterion scores, normalised weights, 0–1 score, rank, priority category, and explanation. Rerank endpoints on both stateless and per-run paths.
- Action brief engine: rule-based task extraction from Confirmed requirements with template catalogue; dependency validation that strips self, duplicate, and unknown references; Kahn's topological sort with deterministic tie-breaking; cycle detection; blocked-task propagation; parallel groups; graph nodes and edges ready for frontend rendering.
- Technology recommendation engine: software-only MCDA with documented technology catalogue (frontend / backend / database / auth / deployment / realtime / storage / ai), rule-based stack recipes, Gemini-candidate merge path, dedup by component signature, compatibility checks, six MCDA criteria (dev speed, deployment simplicity, scalability, cost efficiency, maintainability, team familiarity), caller-supplied `team_familiarity` override, and a rerank API.
- Project workspace: `shared_context` text on the project, `GET`/`PUT /api/v1/projects/{id}/context`, and `GET /api/v1/projects/{id}/knowledge` aggregating confirmed / unresolved requirements, open questions, and the latest brief across chats. New analyses inside a project carry forward previously confirmed requirements as Missing carry-overs with no fabricated evidence; conflicting new confirmations are surfaced as warnings instead of silently overwriting.
- Pipeline integration: every analysis call now returns full `requirements`, `questions`, `tasks`, and (software only) `stack_candidates`. Engine failures degrade a run without destroying the core extraction output.
- Error envelope, CORS, validation, bounded retries (via the SDK), and health check all preserved from Round 1.

## 3. Partially completed / known limitations

- `GeminiProvider.extract` and `reconcile` in `app/analysis/gemini_provider.py` work with the installed Google SDK locally but have not been exercised live in this session; mock mode remains the default.
- Semantic support checks in `support.py` remain conservative pattern rules, not full entailment; unusual paraphrases may still land in Unclear.
- Technology scoring rubric uses documented estimates; no live benchmark data.
- Brief approval marker and cross-run requirement identity tracking are not implemented in this round (deferred to Round 3 per scope).

## 4. Remaining blockers

- Authenticated PostgreSQL connection string and `alembic upgrade head` against a real database are still ops-side steps.
- Live Gemini credential is required only if Round 2 demo mandates it; otherwise mock mode is sufficient.

## 5. Test results

- Framework: pytest. Last run: `backend/.venv/bin/python -m pytest -q` → `71 passed`.
- Breakdown: `tests/test_analysis.py` (hybrid extraction + pipeline integration), `tests/test_clarifications.py` (TOPSIS, 9 cases), `tests/test_action_brief.py` (DAG, 9 cases), `tests/test_technology.py` (MCDA, 8 cases), `tests/test_engine_contracts.py` (weight-vector validation), `tests/test_platform.py` (project / chat / analysis / brief CRUD, project context and knowledge integration, shared provider dependency).
- No test makes a live Gemini call.

Not executed in this session: live Gemini request, authenticated PostgreSQL migration, automated browser interaction. Each is called out where it applies.

## 6. Database schema changes

- New Alembic revision `0002_project_shared_context` adds a non-nullable `shared_context` text column to `projects`. `alembic upgrade head` applies both revisions on an empty database.

## 7. API endpoint inventory

See [`docs/FRONTEND_HANDOVER.md`](docs/FRONTEND_HANDOVER.md) for the full table and payload examples. New Round 2 routes:

- `POST /api/v1/clarifications/message`
- `POST /api/v1/clarifications/rank`
- `POST /api/v1/action-brief`
- `POST /api/v1/technology/rank`
- `GET` / `PUT /api/v1/projects/{id}/context`
- `GET /api/v1/projects/{id}/knowledge`
- `POST /api/v1/projects/{p}/chats/{c}/analyses/{r}/clarifications/rank`
- `GET /api/v1/projects/{p}/chats/{c}/analyses/{r}/action-brief`
- `POST /api/v1/projects/{p}/chats/{c}/analyses/{r}/technology/rank`

The OpenAPI schema is at [`docs/openapi.json`](docs/openapi.json).

## 8. Required environment variables

- `DATABASE_URL` (required for every route backed by Postgres; omitted means 503).
- `ANALYSIS_PROVIDER` — `mock` (default) or `gemini`.
- `GEMINI_API_KEY` — required when `ANALYSIS_PROVIDER=gemini`.
- `GEMINI_MODEL` — defaults to `gemini-3.8-flash`.
- `CORS_ORIGINS` — defaults to `http://localhost:5173`.

## 9. Local setup and deployment

- Local: `python -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt && alembic upgrade head && uvicorn app.main:app --reload` (from `backend/`).
- Frontend: `npm install && npm run dev` (from `frontend/`), with `VITE_API_BASE_URL=http://localhost:8000` and `VITE_USE_MOCK_API=false`.
- Deployment: provision PostgreSQL, apply both migrations, inject the four env vars above, deploy `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, place behind a reverse proxy, and limit CORS to the deployed frontend origin.

## 10. Frontend integration instructions

See [`docs/FRONTEND_HANDOVER.md`](docs/FRONTEND_HANDOVER.md). Recommended order: health badge → full analyze → clarifications → action plan → stack → rerank controls → project context / knowledge sidebar. Fixtures for mock-driven UI work are in [`shared/fixtures/`](shared/fixtures/).

## 11. Explicit confirmation

Round 3 features and Gmail integration were **not** implemented in this round. Nothing in this delivery sends email, ingests documents, performs OCR, transcribes audio, or integrates a vector database. The frontend team can build the Round 2 UI entirely against mock Gemini with no further backend algorithm work.
