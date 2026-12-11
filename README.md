# BriefReady

BriefReady turns vague client requests into evidence-backed project briefs. This repository currently provides the application foundation and a **mock** analysis preview. The extraction pipeline and `/api/v1/analyze` are future work.

## Structure

```text
SOLUTION.md          Project specification
backend/             FastAPI, Pydantic schemas, SQLAlchemy and Alembic scaffolding
frontend/            React, Vite, TypeScript and Tailwind CSS
shared/fixtures/     Sample client requests and mock analysis JSON
docs/API_CONTRACTS.md Public data models and HTTP contract
AGENTS.md            Architecture and contributor conventions
```

## Prerequisites

- Node.js 20.19+ or 22.12+ and npm
- Python 3.11–3.14 (use a version supported by spaCy)
- PostgreSQL only for database work

## Frontend

```sh
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173`. “View sample analysis” reads `shared/fixtures/analysis-website.json`; it makes no API or AI call. On Windows PowerShell, use `Copy-Item .env.example .env` and `npm.cmd` if `npm.ps1` is blocked.

Checks: `npm run typecheck`, `npm run lint`, and `npm run build`.

## Backend

```sh
cd backend
python -m venv .venv
# Activate .venv for your shell, then:
python -m pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Open `http://localhost:8000/api/v1/health` for `{"status":"ok"}` or `http://localhost:8000/docs` for OpenAPI. The health check runs without a database or Gemini key. On PowerShell, activate with `.venv\Scripts\Activate.ps1` if allowed, or call `.venv\Scripts\python.exe` directly; use `Copy-Item` for the environment file.

Run backend checks from `backend/` with `python -m pytest`. To inspect migrations once PostgreSQL is configured, set `DATABASE_URL` in `backend/.env`, then run `alembic current`. No tables or revisions are defined in this phase.

## Environment and contracts

`backend/.env.example` documents `DATABASE_URL`, `GEMINI_API_KEY`, and `CORS_ORIGINS`. `frontend/.env.example` documents `VITE_API_BASE_URL`. Only `VITE_` variables are exposed to browser code; keep credentials on the backend. See [API contracts](docs/API_CONTRACTS.md) for schemas, evidence offsets, and the planned analysis route.

The [project specification](SOLUTION.md) describes the later extraction, reconciliation, task graph, and stack ranking work. This phase implements none of those processing features.
