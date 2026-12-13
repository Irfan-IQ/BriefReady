# BriefReady — Authentication & guest mode build prompt

> **Historical note (2026-12):** Google OAuth sign-in, email verification, and password reset
> described in this document have since been removed. Identity is email + password only; signup
> opens a session directly. See `backend/README.md` and `docs/API_CONTRACTS.md` for the current
> `/auth/*` surface.


You are adding authentication to the existing BriefReady app. The product already works end-to-end; this is a scoped change, **not** a rebuild. Work in the existing repo at `/Users/irfanulhaq/Desktop/Projects/BriefReady`.

Read `AGENTS.md` first — module boundaries and the Python/TS conventions it lists are non-negotiable.

## 0. What you're building, in one paragraph

ChatGPT-style auth. Users can **use the app without an account** — in guest mode, every project, chat, analysis, brief version and knowledge edit lives in the browser's `localStorage` only. They can **create an account** (email + password, plus Google OAuth) at any time; signing up or signing in migrates any guest data on that device to the server, then every subsequent read/write goes to Postgres scoped to their user id. Guest data is **never** sent to the server until the user signs up or in. Sessions are cookie-based (httponly, secure in prod). A profile menu in the sidebar shows the user's email with "Settings" and "Sign out"; when signed out it shows "Log in" + "Sign up" CTAs.

## 1. Non-negotiables (read every line)

- **Never** block the UI behind a login screen. The dashboard, intake and the whole 6-tab workspace must work on a cold visit with no account. The "Log in / Sign up" buttons sit in the sidebar footer and in a dismissible top banner on the dashboard that reads something like "You're using BriefReady as a guest. Sign up to save your work across devices."
- **Never** POST guest data to the backend. Not for telemetry, not for "crash reports", not for anything. Guest = server never knows this user exists.
- **Scope every existing platform query by `user_id`**. A signed-in user must not be able to read another user's project by guessing a UUID. The dependency that currently resolves projects must refuse rows whose `user_id` doesn't match the session's user, with a 404 (not 403 — don't leak existence).
- **Keep mock mode working**. `VITE_USE_MOCK_API=true` still bypasses the backend; guest storage must work in mock mode too (same `localStorage` keys).
- **Passwords**: bcrypt (via `passlib[bcrypt]`), cost 12. Never log, never return in API responses, never put in a token payload.
- **Sessions**: opaque random session id in an `httponly`, `samesite=lax`, `secure` (in prod) cookie named `briefready_session`. **Not JWT.** Store sessions in a `sessions` table so we can revoke.
- **Email verification**: send a signed token to the user's email before letting them sign in. In dev, if no SMTP is configured, write the verification link to the server log (mark it clearly as a dev-only path).
- **Rate limit** the login, signup and password-reset routes (something trivial like 10 attempts / IP / 10 min using an in-process bucket is fine — don't pull in Redis for this).
- **Don't invent fields.** When you change the TS types or Pydantic schemas, update them on both sides in the same commit, plus `docs/API_CONTRACTS.md` if it names the changed route.
- **No breaking changes to existing analysis or platform routes' payloads.** You're adding a `user_id` scope and a new `/auth/*` router. Everything else keeps its current JSON contract.
- **Don't** write a "social-login with 5 providers" library. Email+password, Google OAuth, guest. That's it. If the user later wants more, they'll ask.

## 2. Backend work

### 2.1 Dependencies

Add to `backend/requirements.txt` (or equivalent):
- `passlib[bcrypt]`
- `itsdangerous` (signed email tokens)
- `authlib` (Google OAuth)
- `email-validator`

Do **not** add fastapi-users or any batteries-included auth lib. Write the handlers directly — the surface is small.

### 2.2 Settings (`backend/app/config.py`)

Add these fields to `Settings` (all optional so the app still boots without them):

```python
session_cookie_name: str = "briefready_session"
session_cookie_secure: bool = False  # True in prod
session_lifetime_days: int = 30
password_reset_token_lifetime_hours: int = 1
email_verification_token_lifetime_hours: int = 24
auth_token_secret: str | None = None  # itsdangerous signing key; required when auth is on
google_oauth_client_id: str | None = None
google_oauth_client_secret: str | None = None
google_oauth_redirect_uri: str | None = None  # e.g. http://localhost:8000/auth/google/callback
smtp_host: str | None = None
smtp_port: int = 587
smtp_username: str | None = None
smtp_password: str | None = None
smtp_from_address: str = "no-reply@briefready.local"
```

If `auth_token_secret` is missing, `/auth/*` routes return 503 with a clear message. Health check still works.

### 2.3 Models (`backend/app/models.py`)

Add these tables; **don't** re-order or rename existing ones:

```python
class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    # NULL password_hash = OAuth-only account
    password_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

class OAuthIdentity(Base):
    __tablename__ = "oauth_identities"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)      # "google"
    subject: Mapped[str] = mapped_column(String(255), nullable=False)      # provider's user id
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (UniqueConstraint("provider", "subject", name="ux_oauth_identity"),)

class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # 256-bit secrets.token_urlsafe(32)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
```

Then add a nullable `user_id: Mapped[str | None]` FK to **every top-level owner table** — currently that's `projects`. Chats/messages/analysis_runs/brief_versions inherit scope through the project, so they don't need their own FK as long as queries always join through projects.

> Nullable, because existing rows (from pre-auth demo use) have no owner. On first startup after the migration, a backfill step assigns them to a deterministic system "orphan" user you create in-migration, or simply leaves them null and the project-query dependency treats null-owner projects as invisible to everyone. **Pick null-and-invisible**; it's simpler and safer. Document the choice in the migration docstring.

### 2.4 Alembic migration (`backend/alembic/versions/0004_auth.py`)

- Create `users`, `oauth_identities`, `sessions`.
- Add `user_id` column to `projects` with `ON DELETE CASCADE` to `users.id`, nullable, indexed.
- Do **not** down-migrate the Gmail connector tables.
- `downgrade()` must reverse cleanly.

### 2.5 Auth router (`backend/app/routes/auth.py`)

New router, mounted at `/auth`. Endpoints:

- `POST /auth/signup` → body: `{ email, password, display_name? }` → creates user with `email_verified_at=NULL`, hashes password, sends verification email, **does not** create a session. Returns `{ user_id, verification_required: true }`.
- `POST /auth/verify-email` → body: `{ token }` → sets `email_verified_at` and creates a session. Returns `{ user: UserOut }` and sets the cookie.
- `POST /auth/login` → body: `{ email, password }` → refuse if not verified. Creates session, sets cookie. Returns `{ user: UserOut }`.
- `POST /auth/logout` → deletes current session, clears cookie. 204.
- `GET /auth/me` → returns `{ user: UserOut }` or 401. The frontend uses this on page load to tell guest vs. signed in.
- `POST /auth/password-reset/request` → body: `{ email }` → always returns 204 (don't leak existence); if the email exists, email a signed reset token.
- `POST /auth/password-reset/confirm` → body: `{ token, new_password }` → rotates the password_hash and revokes all other sessions for that user.
- `POST /auth/resend-verification` → body: `{ email }` → same leak-proof pattern.
- `GET /auth/google/start` → redirects to Google OAuth consent (state in a short-lived signed cookie).
- `GET /auth/google/callback` → exchanges code, upserts a `users` row (with `email_verified_at=now` since Google verified it) + `oauth_identities` row, creates session, 302 to the frontend `/app`.
- `POST /auth/migrate-guest` → **critical**. Body: the entire guest snapshot (shape in §3.4). Server replays it under the current user, returning a map of `local_id → server_id` for projects, chats, runs, brief versions and knowledge edits. Requires a signed-in session. Idempotent per `migration_token` (random id the client generates and sends; stored so a retry doesn't double-create).

All responses use `snake_case` keys. Errors use the project's existing error-shape conventions.

### 2.6 Session + user dependency

Add `backend/app/auth.py` with:

- `create_session(db, user_id, request) -> Session` (new secret, 30-day expiry).
- `current_user_optional(request, db) -> User | None` — reads cookie, looks up session, touches `last_seen_at`, returns user or None if expired/missing.
- `current_user_required(...)` — same, raises 401 if None.

Wire into `backend/app/dependencies.py`. The existing project/chat routes in `backend/app/routes/platform.py` move from "anyone can read anything" to:

- `list_projects` → `WHERE user_id = current_user.id`.
- `create_project` → sets `user_id = current_user.id`.
- Any single-resource fetch (`get_project`, `list_chats`, `get_analysis`, brief versions, knowledge) → the existing access guard must additionally refuse when the parent project's `user_id != current_user.id` — treat as 404.

The Gmail connector guard in `backend/app/integrations/gmail/` already protects projects with its own opaque cookie; keep that. Just add the user scope on top so another user can't guess a Gmail-protected project id either.

### 2.7 Email sending

A tiny `backend/app/email.py` with one function `send_email(to, subject, body)`. If SMTP settings are missing, write the message (including any link) to the logger at INFO with a `[DEV EMAIL]` prefix. That's the whole thing — we are not building templated transactional email in this change.

### 2.8 Tests

Add `backend/tests/test_auth.py` covering:

- Signup → unverified → cannot log in.
- Verify → log in → `/auth/me` returns the user.
- Wrong password → 401, generic message (no "email not found").
- Password-reset request for unknown email returns 204 (no leak).
- Sign in user A; GET on user B's project id returns 404, not 403.
- Guest migration: POST a snapshot, server returns an id map, replaying the same migration token is a no-op.
- `auth_token_secret` unset → 503 on `/auth/signup`.

Follow the project's existing mock-first test pattern — **no live SMTP, no live Google OAuth** in tests. Fake the `send_email` function and stub Authlib's token exchange.

## 3. Frontend work

### 3.1 Dependencies

No new runtime dependencies. You already have `react-router-dom`, `lucide-react`. Everything else is vanilla React.

### 3.2 Auth context

Create `frontend/src/lib/auth.tsx` exporting an `AuthProvider` + `useAuth()` hook. Shape:

```ts
type AuthState =
  | { kind: 'loading' }
  | { kind: 'guest' }
  | { kind: 'user'; user: { id: string; email: string; display_name: string | null } }

interface AuthContext {
  state: AuthState
  signup: (email: string, password: string, displayName?: string) => Promise<{ verification_required: true }>
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
  requestPasswordReset: (email: string) => Promise<void>
  confirmPasswordReset: (token: string, newPassword: string) => Promise<void>
  resendVerification: (email: string) => Promise<void>
  loginWithGoogle: () => void  // full-page redirect
  verifyEmail: (token: string) => Promise<void>
}
```

On mount, call `GET /auth/me` once; on 200 set `user`, on 401 set `guest`. Store nothing in `localStorage` for auth — the cookie is the source of truth.

Wrap `<App />` in `<AuthProvider>` inside `main.tsx`, outside the router.

### 3.3 Guest storage adapter

Create `frontend/src/lib/guestStore.ts`. It implements **the same `BriefReadyApi` interface** as `frontend/src/lib/api.ts` and `mockApi.ts`, backed by a single `localStorage` key `briefready:guest:v1`:

```ts
interface GuestSnapshot {
  version: 1
  migration_token: string               // generated on first write; sent to server during migration
  projects: Project[]
  chats: Record<string, Chat[]>         // keyed by project_id
  analyses: Record<string, AnalysisRun[]>  // keyed by chat_id
  briefs: Record<string, BriefVersion[]>   // keyed by run_id
  knowledge: Record<string, ProjectKnowledge>  // keyed by project_id
  shared_context: Record<string, string>
}
```

- All ids are client-generated UUIDs (same `crypto.randomUUID()` the mock already uses).
- Reads/writes are synchronous against `localStorage` but the API methods return Promises to keep the contract.
- Calling the analysis endpoints: **guest still needs analysis**. In guest mode `createAnalysis` POSTs to the backend `/analyze` route (which has no auth, same as today), but **does not persist to the server**; the response is stored in `localStorage`. If the backend is unreachable (and the frontend is in mock mode), fall back to `mockApi`'s synthesizer. Do not invent findings.
- A tiny compaction step: cap `localStorage` usage. If the snapshot grows past ~4 MB, the oldest analysis run's full `response` object is swapped for its summary and a `truncated: true` flag; UI shows "Older run data was trimmed to save space — sign up to keep full history."

### 3.4 Routing the API picker

`frontend/src/lib/api.ts` today picks between the real API and `mockApi` based on `VITE_USE_MOCK_API`. Change it to:

1. If `VITE_USE_MOCK_API=true` → `mockApi`. (Unchanged.)
2. Otherwise → a small facade that, **per call**, checks `useAuth().state`:
   - `user` → real HTTP api (fetch with `credentials: 'include'`).
   - `guest` → `guestStore`.
   - `loading` → queue until `state` settles (one-shot), then resolve.

Because the API is consumed from components via the existing hooks in `frontend/src/lib/hooks.ts`, the easiest implementation: pull `auth` into the hooks (via `useAuth`) and switch the underlying adapter there. Do not read React state from a plain module.

### 3.5 Pages & components

New routes (all in `frontend/src/routes/auth/`):

- `/login` → `LoginPage.tsx` — email, password, "Forgot?" link, "Continue with Google" button, "Don't have an account? Sign up" link.
- `/signup` → `SignupPage.tsx` — email, password (min 8, show strength hint), display name (optional), "Continue with Google", link to `/login`.
- `/verify?token=…` → `VerifyEmailPage.tsx` — calls `verifyEmail(token)`, shows success / failure, CTA to `/app`.
- `/forgot-password` → `ForgotPasswordPage.tsx` — email, generic success message no matter what.
- `/reset-password?token=…` → `ResetPasswordPage.tsx` — new password + confirm.

Shared visual style: use the existing `--color-*` tokens and display font. Each auth page is a centered card on a plain `var(--color-surface)` background, ~440 px wide, matching the pitch-deck palette. **No** marketing copy on these pages beyond the wordmark link at top; focus is the form.

Error presentation: a single `role="alert"` div above the form. Field-level errors inline under each input. Submit button disables + shows a `button-spinner` while awaiting.

Migrate-on-signup flow:

1. On a successful `signup` (after verification) or `login`, immediately after the context flips to `user`, call `POST /auth/migrate-guest` with the current `localStorage` snapshot and the `migration_token` already inside it.
2. On success, replace local references to the old client ids with the server-returned ids (update the browser's current route if it points to a guest id — map it to the server id) and delete the guest snapshot.
3. On failure, keep the snapshot and surface a non-blocking banner: "We couldn't move your local work to your account yet. We'll retry next sign-in." Retry on every subsequent `user` state entry while a snapshot exists.
4. If the snapshot is empty, skip the request entirely.

### 3.6 Sidebar profile block

Edit `frontend/src/layout/AppLayout.tsx`:

- Signed in: at the bottom of the sidebar, show the user's display name or email, a chevron-right that opens a small menu with "Settings" (placeholder route for now) and "Sign out".
- Guest: show the "Offline sample mode" footer **only** when `VITE_USE_MOCK_API=true`. When not mock and the user is a guest, show a two-line block: "Guest session · Data stays in this browser" with a "Log in" + "Sign up" split button.
- Never block the sidebar nav behind auth.

Dashboard (`frontend/src/routes/Dashboard.tsx`): when the user is a guest **and** not in mock mode, show a dismissible blue banner above the project grid: "You're using BriefReady as a guest. Projects live in this browser until you create an account." Dismissal persists in `localStorage` under `briefready:ui:guest_banner_dismissed`. Don't show it again after dismissal, even across reloads.

### 3.7 API error-handling for 401

If any API call returns 401 unexpectedly (session expired mid-use), the API facade flips state to `guest` and the next render shows the guest sidebar footer. **Never** redirect to `/login` on 401 — this is a soft downgrade, not a boot-out. The user picks up where they were, now storing locally; on next login we migrate again.

### 3.8 Styles

Append auth-page CSS to `frontend/src/index.css`. Reuse `.card`, `.primary-button`, `.secondary-button` where they exist. Add a `.auth-shell` + `.auth-card` + `.auth-divider` (for the "or" between email form and Google button) + `.field` with label on top, input full-width. Keep it under ~120 new lines.

### 3.9 Types (`frontend/src/types/auth.ts`)

New file. Mirror the server's `UserOut`, verification/reset request/response shapes exactly — `snake_case` on the wire, camelCase never. Export `AuthApi` as the fetch-level interface used by the context.

## 4. Deliverables and definition of done

- `npm run lint` clean.
- `npm run typecheck` clean.
- `npm run build` succeeds.
- `npm run test:mock` still passes (guest mode on the frontend should not change the mock flow test).
- Backend tests listed in §2.8 pass.
- Manual walkthrough:
  1. Open `http://localhost:5173` on a clean browser profile. Create a project, analyse, save a brief. Everything lives in `localStorage`.
  2. Click Sign up. Verify via the dev-email link in the server log. Log in.
  3. See the previous guest project still on the dashboard; open a run — findings and brief versions are all there.
  4. Sign out. Dashboard is empty again (no cross-account leak).
  5. Log back in. The migrated project is still there.
  6. Open the same URL in an incognito window: guest, empty state; dashboard-banner + sidebar-footer CTAs are both visible.
  7. Google OAuth path: click "Continue with Google", come back signed in, `/auth/me` returns the Google-sourced email.
- The `backend/README.md` (or wherever the auth story will live) gets a short section covering: the migration `/auth/*` routes, the required env vars, how to enable Google OAuth locally (mention Google Cloud Console → OAuth client → http://localhost:8000/auth/google/callback).
- A single PR, commits organized by: (a) model + migration, (b) auth router + session dep, (c) scoping existing routes to `user_id`, (d) frontend auth context + guest store, (e) auth pages + sidebar changes, (f) migration flow, (g) tests + docs.

## 5. Explicit non-goals

- **No** magic-link login. Email + password + Google only.
- **No** 2FA, TOTP or passkeys.
- **No** organizations / teams / invites. Single-user accounts.
- **No** usage metering, billing, plan tiers.
- **No** SSO beyond Google.
- **No** account-deletion UI in this change (add an endpoint only if trivial; otherwise leave for later).
- **No** switching away from httponly cookies to Authorization headers / JWT.
- **No** rewriting the existing analysis, Gmail, or engine code. Only platform routes gain a user scope, and only at the query filter level.

## 6. What to ask the user before starting

Only if you need them to decide something this document didn't:

- Which Google OAuth client should the local app use? (If they don't have one yet, they create it; the redirect URI above is the stable value.)
- Is the installed Postgres already seeded with a DB and user for BriefReady? (If not, the migration doc should name how to create one.)

Everything else: follow this file, read the existing code, and ship it.
