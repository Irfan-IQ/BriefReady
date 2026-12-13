# Gmail integration

The Gmail connector is optional. It reads selected mail, imports selected content into a BriefReady project, generates clarification reply previews, and creates or updates Gmail drafts only after an explicit API request. It has no send endpoint. Email content is untrusted analysis input.

## Architecture and module ownership

`backend/app/integrations/gmail/` contains `router.py` (HTTP boundary), `oauth.py` (OAuth and encrypted token lifecycle), `client.py` (small Gmail REST wrapper), `normalizer.py` (safe text conversion and source ranges), `service.py` (analysis/import and draft workflows), `schemas.py` (Pydantic contract), and `exceptions.py` (error helper). The module calls the existing `analyze()` pipeline and project context functions. No Google call occurs at import or application startup. `backend/app/models.py` and migration `0003_gmail_connector` add isolated Gmail tables. Matching TypeScript types are in `frontend/src/types/gmail.ts`.

## Google Cloud Console setup

Create a Google Cloud project, enable the Gmail API, configure the OAuth consent screen, and create an OAuth 2.0 **Web application** client. Add the exact backend `GOOGLE_REDIRECT_URI` to Authorized redirect URIs. During testing, add permitted test users to the consent screen. For local development, use `http://localhost:8000/api/v1/gmail/callback`; use HTTPS in deployment. Configure the app for Gmail API restricted-scope verification before broad production use. Google documents the [web server OAuth flow](https://developers.google.com/identity/protocols/oauth2/web-server), [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes), and [message listing](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list).

The connector requests only `https://www.googleapis.com/auth/gmail.readonly` and `https://www.googleapis.com/auth/gmail.compose`. The latter permits drafting and sending at Google's scope level, but BriefReady implements only draft create/update and never calls Gmail's send API. Google may require restricted-scope verification and security assessment for a production public app.

## Configuration

Set these **backend-only** variables in `backend/.env`:

| Variable | Meaning |
| --- | --- |
| `GMAIL_ENABLED` | `false` by default. `true` enables configured connector routes. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | OAuth Web application client credentials. |
| `GOOGLE_REDIRECT_URI` | Exact registered backend callback URI. |
| `GMAIL_TOKEN_ENCRYPTION_KEY` | Fernet key; generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Back up and rotate deliberately; losing it makes stored tokens unreadable. |
| `FRONTEND_URL` | Trusted frontend origin for fixed callback redirects, e.g. `http://localhost:5173`. |
| `GMAIL_COOKIE_SECURE` | `false` only for local HTTP; set `true` behind production HTTPS. |
| `DATABASE_URL` | PostgreSQL connection with migration `0003` applied. |
| `CORS_ORIGINS` | JSON array containing the exact frontend origin. |

Set `ANALYSIS_PROVIDER=mock` for offline imports. To use live extraction, configure `ANALYSIS_PROVIDER=gemini` and `GEMINI_API_KEY` separately. No Google credential belongs in a `VITE_` variable.

Run `cd backend`, install `requirements-dev.txt`, run `alembic upgrade head`, then start `uvicorn app.main:app --reload`. Gmail is disabled or incomplete when any OAuth setting or the encryption key is missing; Gmail endpoints return 503 while health and existing API routes continue to work. No Google call is made on startup.

## Session and token security

The app currently has no user login. `POST /connect` issues a random 256-bit opaque cookie (`HttpOnly`, `SameSite=Lax`, `Secure` when configured) and stores only its SHA-256 hash with the Gmail connection. The cookie covers `/api/v1` so protected project routes can enforce ownership. Connect stores a single-use state and PKCE S256 verifier for ten minutes. Callback checks both state and cookie, exchanges the code, reads the Gmail profile, verifies scopes, and stores Fernet-encrypted access and refresh tokens server-side. Token refresh happens just before expiry. A revoked refresh token removes the connection and returns `gmail_auth_expired`. Disconnect attempts Google revocation and deletes local tokens regardless of remote revocation result; it keeps the session cookie for access to saved project history. The frontend never receives tokens.

State-changing Gmail routes reject an unexpected browser `Origin`. OAuth redirects go only to the configured `FRONTEND_URL` origin. Gmail-imported projects are hidden from other browser sessions through the normal project/chat/analysis routes. A single project may be accessible to more than one session if each has made a Gmail import into it; this is a session boundary, not a full account/role system. Disconnect keeps the opaque session cookie so the same browser can still access its saved project history, while removing and revoking Gmail credentials. Session loss makes that history inaccessible until a user/account migration path is added. Use HTTPS, `GMAIL_COOKIE_SECURE=true`, secure DB backups, and an external secret manager for deployment. The current platform has no app login and unprotected projects without Gmail imports retain their existing behavior.

## Endpoint inventory

All paths begin with `/api/v1/gmail`. Requests use JSON with `snake_case`; responses use the common `{"error":{"code":"...","message":"..."}}` envelope. All endpoints except `/callback` require configured Gmail. Cookie credentials are required after `/connect`. The frontend must use `credentials: 'include'` on these routes **and** on platform routes for a project containing Gmail imports.

| Method | Path | Request | Success |
| --- | --- | --- | --- |
| `POST` | `/connect` | none | `{authorization_url}`; browser then navigates to URL |
| `GET` | `/callback?state=...&code=...` | Google redirect | 303 to fixed `FRONTEND_URL/?gmail=connected` or `?gmail=denied` |
| `GET` | `/status` | none | `{connected,email,scopes}`; disconnected is 200 |
| `GET` | `/account` | none | connected account status, or 401 |
| `DELETE` | `/disconnect` | none | `{connected:false,email:null,scopes:[]}` |
| `GET` | `/messages?q=&page_token=&page_size=20` | optional Gmail query, token, size 1–100 | `EmailPage` |
| `GET` | `/messages/{message_id}` | ID | `EmailDetail` with safe text body |
| `GET` | `/threads/{thread_id}` | ID | chronological `ThreadDetail` |
| `POST` | `/imports` | `ImportRequest` | 201 `ImportResponse` with saved analysis |
| `POST` | `/replies/preview` | `ReplyPreviewRequest` | editable `ReplyPreview` |
| `POST` | `/drafts` | preview fields, edited `body`, `idempotency_key` | 201 `{draft_id,created}` |
| `PUT` | `/drafts/{draft_id}` | preview fields, edited `body` | `{draft_id,created:false}` |

`EmailSummary` has `id`, `thread_id`, `sender_name`, `sender_email`, `recipients`, `subject`, `timestamp`, `snippet`, `unread`, and `has_attachments`. `EmailDetail` adds `body_text`, `message_id_header`, `references_header`, and `reply_to`. Listing requests Gmail `format=metadata` for each result, so it does not download full bodies. Gmail search query syntax is passed to `q`; the opaque `next_page_token` must be passed unchanged as `page_token`. Empty inbox/search returns `messages:[]` and `next_page_token:null`. Message/thread detail requests use `format=full` only on demand. Attachments are indicated but never downloaded or analyzed. HTML is converted to inert text; scripts, styles, iframes, SVG, remote images, and links are never rendered.

`ImportRequest` is `{project_id,chat_id,source_type:"message"|"thread",source_id,project_type?:"software"|"hardware"|"other"|"unknown",reanalyze?:false}`. Import requires an existing project/chat and a connected Gmail session. It stores one client message, one analysis run, and brief version 1. It uses the same extractor, evidence validator, clarification ranking, task planning, stack recommendation, and project context path as pasted text. Explicit `project_type` takes precedence; when omitted, clear software cues such as “website” are inferred so the existing stack engine can run. `ImportResponse` is `{imported,source_key,source_metadata,analysis}`. A repeat import returns the saved analysis with `imported:false`; `reanalyze:true` creates a new analysis run and brief version without a second client message. Thread messages are sorted chronologically. The normalizer removes common quoted reply-history blocks to reduce duplicate evidence. `source_metadata.messages[]` records each Gmail message ID, thread ID, sender, subject, timestamp, original body, and `[start,end)` / `[body_start,body_end)` offsets into `analysis.response.input.text`. Evidence offsets can therefore be mapped back to an individual email. Analyze only after the user selects and imports a message or thread.

`ReplyPreviewRequest` is `{project_id,chat_id,analysis_id}`. The response contains `recipient`, `subject`, `body`, `original_message_id`, `thread_id`, `project_id`, `analysis_id`, and `question_ids`. It uses saved Unclear/Missing questions ordered by priority, then blocking status; it does not call Gemini again. For a thread, the reply anchors to the latest message from a sender other than the connected account. The recipient is that message's valid `Reply-To` address or sender. The frontend may edit `body` before `POST /drafts`; recipient and subject are checked against the selected conversation. Supply a stable caller-generated `idempotency_key` (8–128 characters) for retries. Repeating the same key and content returns the existing draft ID (`created:false`); reusing the key with different content returns 409. `PUT /drafts/{draft_id}` updates only a draft recorded for the same session and analysis. Gmail `threadId`, MIME `In-Reply-To`, and `References` headers preserve threading where the original RFC Message-ID exists. The user reviews and sends the draft in Gmail.

## Frontend states and error handling

- **Loading:** connect waits for URL; list/search/detail/import/preview/draft show separate pending states. Import and draft actions must not auto-repeat on render.
- **Success:** connected status shows account email; import displays Confirmed/Unclear/Missing from the nested `analysis.response`; draft shows the ID and offers to open Gmail for manual review.
- **Empty:** disconnected status offers connect; empty inbox/search shows no results; zero clarification questions yields a neutral preview.
- **Errors:** `gmail_unavailable` 503 means configuration is off; `gmail_invalid_state` 400 means restart connect; `gmail_auth_expired` or `gmail_not_connected` 401 means reconnect; `gmail_missing_scope` or `gmail_permission_denied` 403 means grant permissions; `gmail_not_found` 404 means item vanished; `gmail_rate_limited` 429 means wait and retry; `gmail_invalid_page_token` or `gmail_invalid_query` 422 means revise search or restart paging; `gmail_network_error`/`gmail_api_error` 502 means Google failed; `gmail_idempotency_conflict` 409 means use the original draft/key or a new key for a deliberate new draft. Generic platform routes return 404 for Gmail-imported projects in unrelated sessions.

## Request examples

```http
GET /api/v1/gmail/messages?q=from%3Aclient%40example.com&page_size=20
POST /api/v1/gmail/imports
Content-Type: application/json

{"project_id":"PROJECT_UUID","chat_id":"CHAT_UUID","source_type":"thread","source_id":"thread_123"}
```

```http
POST /api/v1/gmail/replies/preview
Content-Type: application/json

{"project_id":"PROJECT_UUID","chat_id":"CHAT_UUID","analysis_id":"ANALYSIS_UUID"}
```

The response examples in `shared/fixtures/gmail/` cover every major state and flow. Full field definitions are in `schemas.py`, matching TypeScript types in `frontend/src/types/gmail.ts`, and generated OpenAPI at `/openapi.json`.
Imported analysis responses include `chat_title`, a short summary generated during extraction when Gemini is available. Offline imports use the keyword-based fallback from the email body.

## Known limits and deployment follow-up

Live Google OAuth, Gmail API, and PostgreSQL were not exercised without credentials or a server; automated tests use an isolated SQLite database and mocked Google HTTP. Scope verification/assessment and real HTTPS/cookie deployment are operator tasks. This session cookie is not a substitute for a full user login. A concurrent draft create or a crash after Gmail accepts a draft but before its ID is committed can produce an extra draft; sequential retries are idempotent. Imports of an already imported source reanalyze the saved text rather than refetching new mail; select a new source for new content. Quoted-history removal is heuristic. HTML-to-text is intentionally lossy. The connector only reads and drafts; no send, attachment retrieval, background polling, or automatic analysis exists.
