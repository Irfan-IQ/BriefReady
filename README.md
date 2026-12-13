# BriefReady

> Turn messy client requests into clear, evidence-backed project briefs.

BriefReady is an AI-assisted requirements workspace for developers and project teams. It transforms an unstructured client request into a reviewable brief with confirmed, unclear, and missing requirements—then helps the team decide what to clarify, what to build first, and which technology stacks may fit the project.

## Try the deployed app

- **Frontend:** [brief-ready-dev.vercel.app](https://brief-ready-dev.vercel.app/)
- **Backend API:** [briefready-75d8.onrender.com](https://briefready-75d8.onrender.com)
- **API health check:** [`/api/v1/health`](https://briefready-75d8.onrender.com/api/v1/health)

## Why BriefReady?

Client requests often mix goals, constraints, guesses, and unanswered questions in one long message. BriefReady creates a shared, structured understanding before implementation begins.

The analysis is grounded in the client’s original wording and keeps evidence attached to extracted requirements. It does not present assumptions as confirmed facts.

## Features

### Implemented

- **Editable project briefs** with preview and Markdown views
- **Evidence-backed requirement extraction** from the original request
- Clear separation of **Confirmed**, **Vague**, and **Missing** information
- A checklist of confirmed requirements, including features, deliverables, dates, and responsibilities
- **Smart clarification questions** ranked using TOPSIS across business impact, dependency, and urgency
- **Actionable Draft** generation with ordered tasks, dependencies, stages, and blocking clarifications
- **AI-powered tech-stack recommendations** ranked with weighted Multi-Criteria Decision Analysis (MCDA)
- Personal accounts with sign-up, login, logout, and session-based access
- Multiple projects and project-specific conversations
- Shared project context across chats
- Brief version saving and retrieval
- Optional Gmail connector code for importing email context and preparing drafts; Gmail OAuth is not part of the current deployed scope

### Roadmap

The updated product overview identifies these as future work:

- Multiple input formats, including voice and document uploads
- Version comparison for common, changed, and contradictory requirements
- A shareable client clarification form with response-driven project updates
- Production hardening, broader validation, and an open-source/self-hosting release

## How it works

```text
Client request
      │
      ▼
Text normalization and project context
      │
      ▼
Hybrid analysis: Gemini + NLP + Regex
      │
      ▼
Confirmed / Vague / Missing requirements
      │
      ├── Editable brief and evidence
      ├── Ranked clarification questions
      ├── Dependency-aware action plan
      └── MCDA-ranked technology stacks
```

## Architecture

```text
frontend/   React + TypeScript + Vite
                │ REST API
                ▼
backend/    FastAPI + Pydantic + SQLAlchemy
                │
        ┌───────┼────────┐
        ▼       ▼        ▼
   Gemini API PostgreSQL  Optional Gmail API
```

### Main analysis pipeline

1. Normalize the client request and any shared project context.
2. Extract candidate requirements using a combination of Gemini, NLP, and regex-based signals.
3. Preserve source evidence and classify each requirement by certainty.
4. Generate an editable Markdown brief.
5. Rank clarifications, generate an actionable draft, and recommend technology stacks when requested.

## Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, React Router, Tailwind CSS, Lucide React |
| Backend | Python, FastAPI, Pydantic, Uvicorn |
| AI | Google Gemini via `google-genai` |
| Analysis | Hybrid LLM, NLP, and regex extraction; TOPSIS; MCDA; DAG/Kahn task ordering |
| Data | PostgreSQL, SQLAlchemy, Alembic |
| Authentication | Cookie-based sessions, password hashing, optional Gmail OAuth integration |
| Deployment | Vercel frontend, Render backend |

## Screenshots

The latest UI captures are available in [`screenshots/`](screenshots/).

### Account creation

![BriefReady account creation](screenshots/WhatsApp%20Image%202026-12-14%20at%2002.40.51.jpeg)

### Login

![BriefReady login](screenshots/WhatsApp%20Image%202026-12-14%20at%2002.40.51%20%282%29.jpeg)

### Product workflow

The product overview in the updated submission PDF covers the editable brief, confirmed-details checklist, requirement separation, clarification ranking, action planning, and technology recommendations.

## Local development

### Prerequisites

- Node.js 20+
- Python 3.11+
- PostgreSQL 14+ for persistent accounts and project data
- A Gemini API key for live analysis

### 1. Start the backend

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS/Linux
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Set at least these values in `backend/.env`:

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/briefready
GEMINI_API_KEY=your_gemini_api_key
ANALYSIS_PROVIDER=gemini
GEMINI_MOCK_MODE=false
CORS_ORIGINS=["http://localhost:5173"]
```

Run the database migrations and API:

```bash
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

The API will be available at `http://localhost:8000`. FastAPI’s interactive documentation is available at `http://localhost:8000/docs`.

### 2. Start the frontend

In a second terminal:

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

For live backend integration, set:

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_USE_MOCK_API=false
```

For frontend-only development, keep `VITE_USE_MOCK_API=true`.

## Useful commands

### Frontend

```bash
npm run dev          # Start Vite
npm run build        # Create a production build
npm run preview      # Preview the production build
npm run lint         # Run ESLint
npm run typecheck    # Run TypeScript checks
npm run test:mock    # Exercise the mock API flow
npm run test:real-api
```

### Backend

```bash
pytest
```

The backend test suite covers authentication, analysis contracts, clarification ranking, action briefs, technology ranking, project metadata, Gmail flows, and migration behavior.

## Environment variables

The complete examples are in [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example).

Important backend settings include:

- `DATABASE_URL` — PostgreSQL connection string
- `GEMINI_API_KEY` and optional numbered fallback keys — server-only Gemini credentials
- `GEMINI_MODEL` — Gemini model name
- `ANALYSIS_PROVIDER` and `GEMINI_MOCK_MODE` — live or offline analysis mode
- `CORS_ORIGINS` — allowed frontend origins
- `SESSION_COOKIE_*` — session cookie configuration
- `GMAIL_ENABLED` and Google OAuth variables — optional Gmail integration

Never commit `.env` files, API keys, database credentials, or OAuth secrets.

## Repository structure

```text
BriefReady/
├── backend/
│   ├── app/                 # FastAPI application, analysis engines, routes, integrations
│   ├── alembic/             # Database migrations
│   ├── tests/               # Backend tests
│   └── requirements.txt
├── frontend/
│   ├── src/                 # React routes, components, API client, styles
│   ├── public/              # Static assets and technology logos
│   └── package.json
├── shared/fixtures/         # API and analysis fixtures
└── screenshots/             # Product screenshots
```

## Team

BriefReady was built by **Team Rosters**:

- Siddharth Krishna S
- Adhitya R
- Irfan Ul Haq N
- Mohan S
- Gokul Nath N

## AI assistance

**Gemini was the only AI assistance used. Most of the coding and implementation was done by us, the five members of Team Rosters.**

## License

No license has been specified for this repository yet.
