# BriefReady Backend — Setup & Authentication

## PostgreSQL setup & migrations

If PostgreSQL is not yet seeded with a database and user for BriefReady, create them locally:

```sql
CREATE USER briefready WITH PASSWORD 'briefready';
CREATE DATABASE briefready OWNER briefready;
```

Set `DATABASE_URL` in `backend/.env` and apply all migrations (through `0005_drop_oauth_and_email_verified`):

```sh
cd backend
cp .env.example .env
# Edit DATABASE_URL in .env
alembic upgrade head
uvicorn app.main:app --reload
```

> **Pre-auth data policy (`0004_auth`)**: `projects.user_id` is nullable so pre-auth demo rows migrate cleanly without a backfill user. User-scoped project routes follow a **null-and-invisible** rule: rows with `user_id IS NULL` or owned by another user return `404`.
>
> **`0005_drop_oauth_and_email_verified`**: removes the `oauth_identities` table and the `users.email_verified_at` column. Previously unverified accounts become implicitly verified by column absence; no data backfill is performed.

## Authentication & guest-mode migration

Guest users work entirely in browser `localStorage` (`briefready:guest:v1`) and only call the stateless `POST /api/v1/analyze` endpoint — no project, chat, or brief data is persisted on the server while browsing as a guest.

When a user signs up or logs in, the frontend calls `POST /auth/migrate-guest` once to replay their local snapshot into PostgreSQL under their `user_id`. Sessions are stored in the `sessions` table and delivered via an `HttpOnly`, `SameSite=Lax` cookie (`briefready_session` by default).

### `/auth/*` routes

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/auth/signup` | Create user (`bcrypt` cost 12), open a session, return `{ user }` (`201`). |
| `POST` | `/auth/login` | Authenticate email + password, create session cookie, return `{ user }`. |
| `POST` | `/auth/logout` | Delete active session row and clear session cookie (`204`). |
| `GET` | `/auth/me` | Return `{ user }` for an active session or `401`. |
| `POST` | `/auth/migrate-guest` | Replay `GuestSnapshot` under the current user; idempotent per `(user_id, migration_token)` and returns `local_id -> server_id` maps. |

Login and signup are rate-limited in-process (10 attempts / IP / 10 minutes). Google OAuth sign-in, email verification, and password reset have been removed; identity is email + password only.

### Required & optional auth environment variables

```ini
# Cookie & session lifetime (optional defaults shown)
SESSION_COOKIE_NAME=briefready_session
SESSION_COOKIE_SECURE=false
SESSION_LIFETIME_DAYS=30
```

## Running tests

```sh
cd backend
.venv/bin/python -m pytest
```

All tests run offline against isolated in-memory SQLite databases with mocked Google HTTP for the optional Gmail integration.
