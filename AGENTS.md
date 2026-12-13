# BriefReady repository guide

## Architecture

- `frontend/`: React, Vite, TypeScript, Tailwind CSS. Local mock API for independent work, or the FastAPI service.
- `backend/app/`: FastAPI entry point, settings, SQLAlchemy base/session, and Pydantic API schemas.
- `backend/app/analysis/`: plain-text normalization, independent extractors, evidence validation, comparison, questions, and orchestration.
- `backend/app/dependencies.py`: one provider selection dependency for both analysis routes.
- `backend/app/models.py`, `backend/app/routes/platform.py`, and `backend/alembic/`: PostgreSQL persistence, project/chat routes, and migrations.
- `backend/app/integrations/gmail/`: optional Gmail OAuth, retrieval, selected import, and draft-only connector. It reuses existing analysis/persistence and is disabled by default.
- `backend/app/engines/`: validated clarification ranking, action planning, and stack recommendation engines.
- `docs/PROJECT_CONTEXT.md`: project context and requirement change tracking design; the core shared-context API is implemented.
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
| `backend/app/engines/contracts.py` and `frontend/src/types/engines.ts` | Engine input/output contract | Gmail integration |
| `backend/app/integrations/gmail/` and `frontend/src/types/gmail.ts` | Optional Gmail OAuth, retrieval, import, reply preview, and draft contracts | Extraction algorithms, frontend components, or mail sending |

When changing a public field, update the Pydantic schema, matching TypeScript type, fixture, and `docs/API_CONTRACTS.md` together. Keep extractors independently testable behind plain Python functions or small modules when they are introduced. Regex, spaCy, and Gemini outputs should remain distinct until reconciliation.

## Coding conventions

- Python: type annotations, Pydantic v2, `snake_case` JSON keys, FastAPI dependency injection for sessions. No database connection or Gemini call at import time.
- TypeScript: strict types, functional React components, explicit API types, no `any` for contract data.
- Evidence spans use `[start, end)` character offsets into the original text. Confirmed and unclear findings require evidence; missing decisions cite none.
- Task IDs in `depends_on` must refer to other tasks and form an acyclic graph. Brief text contains only confirmed details and explicit “To be confirmed” fields.
- Credentials stay in untracked `.env` files or deployment secrets. Never commit a real API key or client data.

## Development constraints

BriefReady's existing design system in `frontend/src/index.css` is the single source of truth for frontend colours, typography, surfaces, borders, and shadows. External screenshots are references for layout and interactions only. Never copy their colours or dark mode appearance. New workspace UI must inherit the shared light lavender theme and must not activate dark mode from operating system or browser preferences.

Keep extraction tests offline using `MockGeminiProvider`; no automated test should make live Gemini or Gmail calls. Health and mock analysis must work without PostgreSQL, an NLP model download, or API credentials. Gmail is an optional isolated integration with mocked Google HTTP in tests. It must never send email or download attachments. Keep tests focused on contract validity and behavior, not implementation copies.

Platform routes use the shared response contract and never edit extraction modules. Brief edits append a new version; pass the latest `base_version` and return 409 for stale edits. The frontend mock adapter must not present fixture findings for a different client request.

## Gmail integration boundary

Keep Gmail network and OAuth code inside `backend/app/integrations/gmail/`. Import selected mail through the existing `analyze()` pipeline, then persist the original text, source metadata, analysis run, and brief version. The platform access guard protects projects containing Gmail imports with the connector's opaque session cookie. Do not return tokens, log private message bodies, poll mail in the background, or send messages. Use mocked Google HTTP and the mock Gemini provider in tests. When changing Gmail response fields, update `frontend/src/types/gmail.ts`, `docs/GMAIL_INTEGRATION.md`, OpenAPI, and the handover fixtures together.
