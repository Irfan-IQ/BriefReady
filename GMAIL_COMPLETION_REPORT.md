# Gmail connector completion report

Date: 2026-12-11. Scope: optional, isolated Gmail backend integration for BriefReady. No frontend pages or components were changed.

## Implemented

1. Optional Gmail configuration and clear 503 response when disabled or incomplete. Health, mock analysis, and legacy project routes work without Gmail credentials or migration `0003`. No Google call occurs at startup.
2. Google OAuth 2.0 Web flow with single-use, session-bound state, PKCE S256, exact configured callback, fixed trusted frontend redirect, scope verification, encrypted server-side access/refresh tokens, automatic refresh, connected account status, and disconnect/revocation attempt. The connector requests `gmail.readonly` and `gmail.compose`; it has no send route or send API call.
3. Gmail REST wrapper for account, inbox/search with pagination, message detail, and chronological thread detail. Listings use Gmail metadata format; bodies are fetched only for detail/import. Plain text is preferred; HTML is reduced to inert text. Multipart, base64url, charset, and attachment-presence handling are included. Attachments are never downloaded.
4. On-demand single-message/thread import through the existing analysis pipeline and project context logic. Original content and per-message source ranges are returned and saved. Imports create a client message, analysis run, and first brief version. Duplicate import returns the saved run; deliberate reanalysis creates a new run without a duplicate message. Clear software cues enable the existing technology ranking path.
5. Clarification reply preview from saved unresolved questions in priority order. Editable body, checked recipient/subject, Gmail-threaded MIME draft creation/update, and sequential retry idempotency. The user must explicitly request draft creation or update; no email is sent.
6. Gmail-imported projects are limited to the importing browser session across the existing project, chat, message, and analysis routes. Other sessions receive 404 or a filtered project list. Token storage and Gmail draft access are also session-bound.
7. API, frontend handover, environment template, TypeScript types, generated OpenAPI, and 13 realistic response/error fixtures documented.

## Files created

- `backend/app/integrations/gmail/{router,oauth,client,normalizer,service,schemas,exceptions}.py` and package markers.
- `backend/alembic/versions/0003_gmail_connector.py`.
- `backend/tests/test_gmail.py`, `backend/tests/test_gmail_migration.py`.
- `backend/scripts/generate_gmail_fixtures.py` and `shared/fixtures/gmail/*.json` (13 fixtures).
- `frontend/src/types/gmail.ts` (types only; no UI change).
- `docs/GMAIL_INTEGRATION.md` and this report.

## Existing files modified

- `backend/app/config.py`, `backend/.env.example`, `backend/requirements.txt`, `backend/requirements-dev.txt`: optional Gmail settings and explicit HTTP/encryption dependencies.
- `backend/app/models.py`: Gmail connection, OAuth state, import, and draft mapping tables.
- `backend/app/main.py`: Gmail router composition, credentialed CORS, PUT support, and preserved structured Gmail error codes.
- `backend/app/routes/platform.py`: session guard for projects containing Gmail imports; legacy databases without Gmail tables still work.
- `docs/API_CONTRACTS.md`, `docs/FRONTEND_HANDOVER.md`, `docs/openapi.json`, `README.md`, `AGENTS.md`: contracts, setup, architecture, and handover.

## Migration

`0003_gmail_connector` follows `0002_project_shared_context` and creates `gmail_connections`, `gmail_oauth_states`, `gmail_imports`, and `gmail_drafts`. Tokens are Fernet-encrypted in `gmail_connections`; the random session cookie is stored only as a SHA-256 hash. Apply with `cd backend && alembic upgrade head` after setting `DATABASE_URL`. The new migration is smoke-tested against an in-memory SQLite database with pre-existing platform tables. An authenticated PostgreSQL migration was not run in this environment.

## API endpoints

All paths are under `/api/v1/gmail`:

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/connect` | Create state/PKCE challenge and return Google authorization URL. |
| GET | `/callback` | Exchange code, verify account/scopes, redirect to trusted frontend. |
| GET | `/status` | Connected or disconnected session status. |
| GET | `/account` | Connected Gmail account. |
| DELETE | `/disconnect` | Attempt revocation and delete local credentials. |
| GET | `/messages` | Inbox/search page with metadata only. |
| GET | `/messages/{message_id}` | Full message detail as safe text. |
| GET | `/threads/{thread_id}` | Chronological thread detail. |
| POST | `/imports` | Selected email/thread analysis and persistence. |
| POST | `/replies/preview` | Deterministic clarification reply preview. |
| POST | `/drafts` | Explicit draft creation with idempotency key. |
| PUT | `/drafts/{draft_id}` | Explicit update of a session-owned draft. |

See `docs/GMAIL_INTEGRATION.md` for exact request/response shapes, error codes, examples, and browser states. The import response nests the existing `AnalysisRunRead` and returns `source_metadata` for evidence traceability.

## Verification

- Baseline before changes: **71 passed** (`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider`, from `backend/`).
- Final: **88 passed** (`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests`, from `backend/`). Seventeen added tests cover disabled/missing config, pre-migration platform compatibility, OAuth success/invalid state/denial/scopes, token encryption/refresh/revocation, session isolation, search/pagination/error mapping, message/thread parsing, source offsets, import/dedup/reanalysis, latest external sender selection, degraded provider handling, reply preview, draft create/retry/update/threading, and migration creation. All Google HTTP is mocked. No test makes a live Gmail or Gemini request.
- Nine response fixtures were parsed through their Pydantic models. `git diff --check` passed. Generated OpenAPI includes all Gmail endpoints.
- `npm run typecheck` is currently blocked by an existing `frontend/src/lib/mockApi.ts` assertion: its fixture questions omit `reason`, `ambiguity`, `blocking`, and `suggested_format` required by `ClarificationQuestion`. No frontend component or adapter was changed for this Gmail task.

## Remaining setup and limitations

- Configure a Google Cloud OAuth Web client, Gmail API, consent screen/test users, redirect URI, backend secrets, PostgreSQL URL, and run `alembic upgrade head`; use HTTPS and `GMAIL_COOKIE_SECURE=true` in deployment. Live OAuth/Gmail and live PostgreSQL integration were **not verified** here.
- The application has no user accounts. Gmail uses a 30-day opaque browser session, and imported project history remains tied to that cookie after disconnect. Losing the cookie makes that history inaccessible until a future account migration. Ordinary projects without Gmail imports retain the existing unauthenticated behavior.
- Sequential draft retries are idempotent; a concurrent create or crash after Gmail accepts a draft but before its ID is committed may leave a duplicate draft. Quoted-reply removal is heuristic. Reanalysis of an existing import uses saved text, not a refetch of newly arrived mail. HTML conversion is intentionally lossy. Large mailboxes incur one metadata call per listed message.
- Gmail's `gmail.compose` scope permits sending at Google's authorization level, but this code implements **no send endpoint or send API call**. The user reviews and sends drafts manually in Gmail.

## Integration instructions

The frontend developer can use `frontend/src/types/gmail.ts`, `docs/GMAIL_INTEGRATION.md`, `docs/FRONTEND_HANDOVER.md`, and `shared/fixtures/gmail/` independently. Send `credentials: 'include'` on Gmail calls and on normal project routes once a project contains Gmail imports. After connect, navigate to the returned Google URL; on callback, refresh status. Fetch inbox metadata, then detail/thread on selection, import only on explicit user action, and use the returned standard analysis response for Confirmed/Unclear/Missing and other existing UI sections. Preview a reply, allow body editing, then create or update a draft only on explicit user action. No frontend sends mail through this API.
