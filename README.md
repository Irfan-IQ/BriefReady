# BriefReady

> Turn messy client requests into clear, evidence-backed project briefs.

BriefReady is an AI-assisted requirements workspace for developers and project teams. It transforms an unstructured client request into a reviewable brief with confirmed, unclear, and missing requirements, then helps the team decide what to clarify, what to build first, and which technology stacks may fit the project.

<p align="center">
  <a href="https://brief-ready-dev.vercel.app/">
    <img src="screenshots/hero.jpeg" alt="BriefReady hero workspace" width="900">
  </a>
</p>

<p align="center"><strong>See the live demo:</strong> <a href="https://brief-ready-dev.vercel.app/">brief-ready-dev.vercel.app</a></p>

## Try the deployed app

- **Frontend:** [brief-ready-dev.vercel.app](https://brief-ready-dev.vercel.app/)
- **Backend API:** [briefready-75d8.onrender.com](https://briefready-75d8.onrender.com)
- **API health check:** [`/api/v1/health`](https://briefready-75d8.onrender.com/api/v1/health)

## Why BriefReady?

Client requests often mix goals, constraints, guesses, and unanswered questions in one long message. BriefReady creates a shared, structured understanding before implementation begins.

The analysis is grounded in the client's original wording and keeps evidence attached to extracted requirements. It does not present assumptions as confirmed facts.

## Features

### Implemented

#### Editable project briefs

Create a structured brief from a client request, review it in Preview mode, switch to Markdown, copy it, download it, and save new versions.

![Editable project brief](screenshots/ss9.jpeg)

#### Evidence-backed requirement extraction

BriefReady keeps the generated brief grounded in the original request and separates what is confirmed from what still needs clarification.

#### Confirmed, vague, and missing requirements

Make uncertainty visible before development begins. Confirmed requirements stay distinct from details that are vague or missing in the overall brief view above.

#### Confirmed-details checklist

Track the requirements that the client has explicitly confirmed with a focused must-have checklist. The confirmed requirements are surfaced directly inside the overall brief view above.

#### Smart clarification questions

Generate and rank questions using TOPSIS across business impact, dependency, and urgency. Select blocking questions and prepare them for the client.

![Ranked clarification questions](screenshots/ss7.jpeg)

#### Actionable Draft

Turn requirements into an ordered execution plan with stages, task dependencies, ready work, and blockers that need answers first.

![Actionable project draft](screenshots/ss8.jpeg)

#### AI-powered tech-stack recommendations

Compare candidate stacks using weighted Multi-Criteria Decision Analysis (MCDA), with scores, technology components, advantages, and tradeoffs.

![Technology stack recommendations](screenshots/ss6.jpeg)

#### Personal accounts and access

Create an account, sign in securely, and keep project work associated with the right user.

#### Multiple projects and conversations

Create separate projects for different clients or initiatives, then keep project conversations and details organized in one workspace.

#### Shared project context

Project details, chats, and shared context stay together so important decisions carry across conversations. The main workspace shown at the top of this README is the clearest view of this flow.

#### Brief version saving and retrieval

Save new brief versions and move between Preview and Markdown views while keeping the latest project understanding accessible. The overall brief screen above shows the version selector and save controls.

### Roadmap

The updated product overview identifies these as future work:

- Multiple input formats, including voice and document uploads
- Version comparison for common, changed, and contradictory requirements
- A shareable client clarification form with response-driven project updates
- Production hardening, broader validation, and an open-source/self-hosting release

## How it works

```text
Client request
      |
      v
Offset-preserving source segmentation and project context
      |
      v
Gemini atomic extraction + independent NLP and regex checks
      |
      v
Canonical requirement ledger
      |
      +-- Deterministically rendered editable brief and original evidence
      +-- Ranked clarification questions
      +-- Dependency-aware action plan
      +-- MCDA-ranked technology stacks
```

## Architecture

```text
frontend/   React + TypeScript + Vite
                | REST API
                v
backend/    FastAPI + Pydantic + SQLAlchemy
                |
        +-------+--------+
        v       v        v
   Gemini API PostgreSQL  Optional Gmail API
```

### Main analysis pipeline

The current Phase 4 implementation, project requirement ledger, evaluation results, and deployment profiles are documented in [Phase 4 architecture](docs/PHASE4_ARCHITECTURE.md), [implementation report](docs/PHASE4_IMPLEMENTATION_REPORT.md), and [deployment profiles](docs/PHASE4_DEPLOYMENT.md).

1. Normalize the client request and any shared project context.
2. Segment the original source with stable IDs and exact character offsets.
3. Ask Gemini once for atomic requirements and source segment IDs; resolve those IDs to original evidence.
4. Keep classification, modality, and verification separate in an in-memory requirement ledger. Run independent spaCy and regex checks, then optional local embedding retrieval, NLI, and reverse source coverage checks.
5. Render the editable Markdown brief from the ledger without adding commitments.
6. Rank clarifications, generate an actionable draft, and recommend technology stacks when requested.

Local semantic verification uses optional CPU ONNX assets. See [deployment and model selection](docs/semantic-verification.md). The API reports incomplete verification when those assets are unavailable.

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

The API will be available at `http://localhost:8000`. FastAPI's interactive documentation is available at `http://localhost:8000/docs`.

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

- `DATABASE_URL` - PostgreSQL connection string
- `GEMINI_API_KEY` and optional numbered fallback keys - server-only Gemini credentials
- `GEMINI_MODEL` - Gemini model name
- `ANALYSIS_PROVIDER` and `GEMINI_MOCK_MODE` - live or offline analysis mode
- `CORS_ORIGINS` - allowed frontend origins
- `SESSION_COOKIE_*` - session cookie configuration
- `GMAIL_ENABLED` and Google OAuth variables - optional Gmail integration

Never commit `.env` files, API keys, database credentials, or OAuth secrets.

## Repository structure

```text
BriefReady/
+-- backend/
|   +-- app/                 # FastAPI application, analysis engines, routes, integrations
|   +-- alembic/             # Database migrations
|   +-- tests/               # Backend tests
|   +-- requirements.txt
+-- frontend/
|   +-- src/                 # React routes, components, API client, styles
|   +-- public/              # Static assets and technology logos
|   +-- package.json
+-- shared/fixtures/         # API and analysis fixtures
+-- screenshots/             # Product screenshots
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
