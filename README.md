# BriefReady

BriefReady turns vague client requests into evidence-backed project briefs. The backend analyzes pasted plain text through Gemini, spaCy, and Regex extractors, and stores project, chat, analysis, and brief history in PostgreSQL. Mock Gemini mode is available only when explicitly configured for offline development or testing. The frontend can use a local sample store or the real API.

## Structure

```text
SOLUTION.md          Project specification
backend/             FastAPI, extraction modules, SQLAlchemy models and Alembic migrations
frontend/            React, Vite, TypeScript and Tailwind CSS
shared/fixtures/     Sample client requests and mock analysis JSON
docs/API_CONTRACTS.md Public data models and HTTP contract
AGENTS.md            Architecture and contributor conventions
```

## Prerequisites

- Node.js 20.19+ or 22.12+ and npm
- Python 3.11–3.14 (use a version supported by spaCy)
- PostgreSQL for the connected project/chat workflow

## Frontend

```sh
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173`. With `VITE_USE_MOCK_API=true`, project/chat/analysis/brief data stays in browser localStorage, and the prefilled bakery request uses `shared/fixtures/analysis-website.json`. Other text is stored without fabricated findings. Set `VITE_USE_MOCK_API=false` to use FastAPI after configuring PostgreSQL. On Windows PowerShell, use `Copy-Item .env.example .env` and `npm.cmd` if `npm.ps1` is blocked.

Checks: `npm run typecheck`, `npm run lint`, `npm run build`, and `npm run test:mock`. With a local backend running in mock Gemini mode, set `BRIEFREADY_TEST_API_URL=http://127.0.0.1:8000` and run `npm run test:real-api` to verify the frontend API adapter against FastAPI.

## Backend

```sh
cd backend
python -m venv .venv
# Activate .venv for your shell, then:
python -m pip install -r requirements-dev.txt
cp .env.example .env
# Create the briefready PostgreSQL database and set DATABASE_URL in .env.
alembic upgrade head
uvicorn app.main:app --reload
```

The initial migration creates projects, chats, messages, analysis runs, and brief versions. Open `http://localhost:8000/api/v1/health` for `{"status":"ok"}` or `http://localhost:8000/docs` for OpenAPI. `POST /api/v1/analyze` remains stateless; `POST /api/v1/projects/{project_id}/chats/{chat_id}/analyses` persists the request, response, and first brief version. Mock mode (`ANALYSIS_PROVIDER=mock`) makes no Gemini request and is intended only for local/offline work. Production uses Gemini by default: set `GEMINI_API_KEY` plus optional `GEMINI_API_KEY_1`, `GEMINI_API_KEY_2`, and so on, only in backend/Render secrets. The backend automatically fails over eligible keys without exposing them; missing or exhausted credentials return a clear service error rather than mock output. On PowerShell, activate with `.venv\Scripts\Activate.ps1` if allowed, or call `.venv\Scripts\python.exe` directly; use `Copy-Item` for the environment file.

Run backend checks from `backend/` with `python -m pytest`. Tests use an isolated SQLite database for the mock workflow. A PostgreSQL server is required for production migrations and persistence.

Both analysis routes disclose reduced coverage through `analysis_status=degraded` and `warnings` when mock Gemini, a reduced spaCy mode, or an extractor failure is involved. This keeps the offline workflow usable without presenting partial results as complete.

## Environment and contracts

`backend/.env.example` documents `DATABASE_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `ANALYSIS_PROVIDER`, `CORS_ORIGINS`, cookie-session settings, and the optional Gmail connector settings. With `VITE_USE_MOCK_API=false`, visitors start in guest mode (`localStorage` key `briefready:guest:v1`) and can sign up or log in at any time to migrate their local projects to PostgreSQL; see [backend auth & migration setup](backend/README.md). `frontend/.env.example` documents `VITE_API_BASE_URL` and `VITE_USE_MOCK_API`. Only `VITE_` variables are exposed to browser code; keep credentials on the backend. See [API contracts](docs/API_CONTRACTS.md) for schemas and evidence offsets.

### Optional Gmail connector

The connector is off by default. Configure `GMAIL_ENABLED=true`, a Google OAuth Web client, exact callback URI, a Fernet encryption key, and the trusted frontend origin in `backend/.env`; apply `alembic upgrade head`. Use Google Cloud Console to enable the Gmail API and register `http://localhost:8000/api/v1/gmail/callback` for local development. The frontend must send cookies (`credentials: 'include'`) to Gmail and Gmail-imported project routes. Selected email or thread imports use the existing analysis pipeline. Reply previews and Gmail drafts require explicit action; the API cannot send email. See [Gmail integration setup and contracts](docs/GMAIL_INTEGRATION.md) and [frontend handover](docs/FRONTEND_HANDOVER.md).

The [project specification](SOLUTION.md) also describes document/audio ingestion and shared project uploads; those remain outside this work. spaCy uses `en_core_web_sm` when installed; otherwise it runs a conservative token-level fallback with a warning in the response. To enable full parsing locally, run `python -m spacy download en_core_web_sm` in the backend environment.
