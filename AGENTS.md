# BriefReady repository guide

## Architecture

- `frontend/`: React, Vite, TypeScript, Tailwind CSS. Local mock API for independent work, or the FastAPI service.
- `backend/app/`: FastAPI entry point, settings, SQLAlchemy base/session, and Pydantic API schemas.
- `backend/app/analysis/`: plain-text normalization, independent extractors, evidence validation, comparison, questions, and orchestration.
- `backend/app/dependencies.py`: one provider selection dependency for both analysis routes.
- `backend/app/models.py`, `backend/app/routes/platform.py`, and `backend/alembic/`: PostgreSQL persistence, project/chat routes, and migrations.
- `backend/app/engines/contracts.py`: validated boundaries for future clarification ranking, action planning, and stack recommendations; algorithms are not implemented.
- `docs/PROJECT_CONTEXT.md`: shared project context and requirement change tracking design, not runtime behavior.
- `shared/fixtures/`: example client inputs and mock analysis responses consumed by both sides.
- `docs/`: product source material and API contract.

`SOLUTION.md` is the project specification. `docs/product/solution-outline.md` and `docs/product/problem-statement.md` provide supplementary context. Keep original request wording and source evidence; never present assumptions as confirmed client facts.

## Module ownership and boundaries

| Area | Owns | Does not own |
| --- | --- | --- |
| `frontend/src` | Input and review UI, presentation, API client when added | Extraction or API credentials |
| `backend/app/schemas.py` | Runtime JSON contract | Extraction logic |
| `backend/app/main.py` and `backend/app/dependencies.py` | API composition, provider selection, shared errors | Extraction or AI prompts |
| `backend/app/analysis` | Extraction and reconciliation | Database persistence, frontend display, stack ranking, or DAG task planning |
| `backend/app/db.py` and `backend/alembic` | SQLAlchemy sessions and migrations | HTTP response shaping |
| `backend/app/models.py` and `backend/app/routes/platform.py` | Project, chat, message, analysis, and immutable brief history | Extraction decisions |
| `frontend/src/components` and `frontend/src/lib` | Workspace UI and API adapters | Extraction rules |
| `shared/fixtures` | Stable development examples | Production data |
| `backend/app/engines/contracts.py` and `frontend/src/types/engines.ts` | Next-engine input/output contract | Engine algorithms |

When changing a public field, update the Pydantic schema, matching TypeScript type, fixture, and `docs/API_CONTRACTS.md` together. Keep extractors independently testable behind plain Python functions or small modules when they are introduced. Regex, spaCy, and Gemini outputs should remain distinct until reconciliation.

## Coding conventions

- Python: type annotations, Pydantic v2, `snake_case` JSON keys, FastAPI dependency injection for sessions. No database connection or Gemini call at import time.
- TypeScript: strict types, functional React components, explicit API types, no `any` for contract data.
- Evidence spans use `[start, end)` character offsets into the original text. Confirmed and unclear findings require evidence; missing decisions cite none.
- Task IDs in `depends_on` must refer to other tasks and form an acyclic graph. Brief text contains only confirmed details and explicit “To be confirmed” fields.
- Credentials stay in untracked `.env` files or deployment secrets. Never commit a real API key or client data.

## Development constraints

The extraction phase supports pasted plain text only. Do not add Gmail, OAuth, Whisper, document ingestion, microservices, TOPSIS, DAG planning, or MCDA ranking. Keep tests offline using `MockGeminiProvider`; no tests should make live Gemini calls. Health and mock analysis must work without PostgreSQL, an NLP model download, or API credentials. Keep tests focused on contract validity and behavior, not implementation copies.

Platform routes use the shared response contract and never edit extraction modules. Brief edits append a new version; pass the latest `base_version` and return 409 for stale edits. The frontend mock adapter must not present fixture findings for a different client request.

## Integration rules for the next two developers

- Agent A owns `backend/app/engines/clarifications.py`, `backend/app/engines/action_brief.py`, and matching focused tests under `backend/tests/`. Use `backend/app/engines/contracts.py`; ask the integrator before changing shared contracts.
- Agent B owns `backend/app/engines/technology.py` and matching focused tests under `backend/tests/`. Use the same contracts; do not modify Agent A's modules.
- The integrator owns `backend/app/analysis/`, `backend/app/main.py`, `backend/app/routes/platform.py`, `backend/app/dependencies.py`, shared Pydantic/TypeScript schemas, migrations, frontend API adapter, and cross-engine wiring. This prevents concurrent edits to shared surfaces.
- Neither engine agent should make live Gemini calls in tests. Both should return evidence-preserving data and leave unsupported details unresolved. The project context design in `docs/PROJECT_CONTEXT.md` is a later integration task.
