# BriefReady Backend — Setup & Authentication

## PostgreSQL setup & migrations

If PostgreSQL is not yet seeded with a database and user for BriefReady, create them locally:

```sql
CREATE USER briefready WITH PASSWORD 'briefready';
CREATE DATABASE briefready OWNER briefready;
```

Set `DATABASE_URL` in `backend/.env` and apply all migrations (including `0004_auth`):

```sh
cd backend
cp .env.example .env
# Edit DATABASE_URL and AUTH_TOKEN_SECRET in .env
alembic upgrade head
uvicorn app.main:app --reload
```

> **Pre-auth data policy (`0004_auth`)**: `projects.user_id` is nullable so existing demo rows migrate cleanly without a backfill user. User-scoped project routes follow a **null-and-invisible** rule: rows with `user_id IS NULL` or owned by another user return `404`.

## Authentication & guest-mode migration

Guest users work entirely in browser `localStorage` (`briefready:guest:v1`) and only call the stateless `POST /api/v1/analyze` endpoint — no project, chat, or brief data is persisted on the server while browsing as a guest.

When a user signs up (and verifies their email), logs in, or authenticates with Google, the frontend calls `POST /auth/migrate-guest` once to replay their local snapshot into PostgreSQL under their `user_id`. Sessions are stored in the `sessions` table and delivered via an `HttpOnly`, `SameSite=Lax` cookie (`briefready_session` by default).

### `/auth/*` routes

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/auth/signup` | Create unverified user (`bcrypt` cost 12) and send signed verification email (`{ user_id, verification_required: true }`). |
| `POST` | `/auth/verify-email` | Verify signed email token, stamp `email_verified_at`, create session cookie, return `{ user }`. |
| `POST` | `/auth/login` | Authenticate verified email + password, create session cookie, return `{ user }`. |
| `POST` | `/auth/logout` | Delete active session row and clear session cookie (`204`). |
| `GET` | `/auth/me` | Return `{ user }` for an active session or `401`. |
| `POST` | `/auth/resend-verification` | Leak-proof (`204`) resend of verification email for unverified accounts. |
| `POST` | `/auth/password-reset/request` | Leak-proof (`204`) signed password-reset email request. |
| `POST` | `/auth/password-reset/confirm` | Rotate `password_hash` and revoke existing sessions (`204`). |
| `GET` | `/auth/google/start` | Redirect to Google OAuth consent with signed short-lived state cookie. |
| `GET` | `/auth/google/callback` | Exchange code, upsert verified `users` + `oauth_identities`, set session cookie, `302` to `/app`. |
| `POST` | `/auth/migrate-guest` | Replay `GuestSnapshot` under the current user; idempotent per `(user_id, migration_token)` and returns `local_id -> server_id` maps. |

Login, signup, verification resend, and password-reset endpoints are rate-limited in-process (10 attempts / IP / 10 minutes). If `AUTH_TOKEN_SECRET` is unset, `/auth/*` routes return `503` while `/api/v1/health` and `/api/v1/analyze` remain available.

### Required & optional auth environment variables

```ini
# Required to enable /auth/* routes (generate with: python -c "import secrets; print(secrets.token_urlsafe(32))")
AUTH_TOKEN_SECRET=

# Cookie & token lifetimes (optional defaults shown)
SESSION_COOKIE_NAME=briefready_session
SESSION_COOKIE_SECURE=false
SESSION_LIFETIME_DAYS=30
EMAIL_VERIFICATION_TOKEN_LIFETIME_HOURS=24
PASSWORD_RESET_TOKEN_LIFETIME_HOURS=1

# Optional SMTP for verification and password-reset emails.
# When SMTP_HOST is empty, links are logged at INFO with a [DEV EMAIL] prefix.
SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM_ADDRESS=no-reply@briefready.local

# Optional Google OAuth sign-in
GOOGLE_OAUTH_CLIENT_ID=
GOOGLE_OAUTH_CLIENT_SECRET=
GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8000/auth/google/callback
```

### Enabling Google OAuth locally

1. Open **Google Cloud Console → APIs & Services → Credentials**.
2. Configure the OAuth consent screen (External or Internal) with `openid`, `email`, and `profile` scopes.
3. Click **Create Credentials → OAuth client ID** and choose **Web application**.
4. Add `http://localhost:8000/auth/google/callback` under **Authorized redirect URIs**.
5. Copy the Client ID and Client Secret into `backend/.env` as `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, and `GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8000/auth/google/callback`.
6. Ensure `FRONTEND_URL=http://localhost:5173` (and `CORS_ORIGINS=["http://localhost:5173"]`) so the post-login `302` lands on `/app`.

## Running tests

```sh
cd backend
.venv/bin/python -m pytest
```

All tests run offline against isolated in-memory SQLite databases with mocked email delivery and stubbed OAuth exchanges.
