# Product updates

The release experience lives in `frontend/src/components/ProductUpdates.tsx`, with light lavender styles in `product-updates.css`. It uses the shared `Modal` component, which now traps keyboard focus and keeps focus and body scroll stable when dialog callbacks change.

## Entry points and behavior

- The top bar includes **What's New** (a Sparkles icon on narrow screens). The profile menu includes the same entry for both guests and accounts. The notification bell retains its existing purpose.
- An unacknowledged release opens its three-step walkthrough after authentication settles and the intro splash finishes. Automatic opening is limited to workspace pages; manual opening also works on About and Under the Hood.
- Next, Back and step indicators navigate without leaving the page. Closing, Escape, backdrop dismissal, Got it, or an Explore action acknowledge the release. The manual entry opens the latest release panel with date, feature cards, locations and a View walkthrough action.
- Unfinished steps are saved when changed. Replaying an acknowledged release never resets its acknowledgement.

## Persistence and deployment

Apply the backend migration **before deploying the backend code**:

```sh
cd backend
alembic upgrade head
```

Migration `0016_user_release_ack` adds nullable `users.last_seen_release`. Existing users start unacknowledged. `/auth/me`, signup and login return this field. The authenticated `POST /auth/release-acknowledgement` endpoint accepts `{ "release_id": "briefready-update-2026-12-v1" }`, updates only the session's account, and is idempotent.

The browser saves `{ acknowledged, step }` under `briefready:updates:<encoded identity>:<release ID>`. Guest identity is `guest`; accounts use `user:<user ID>`, so accounts and guests never inherit each other's acknowledgement. Either a matching server acknowledgement or a local acknowledgement suppresses automatic opening. The browser fallback writes before calling the API. If the API fails, it retries at the next mount/sign-in or online event. Other tabs receive acknowledgement through storage events. When localStorage is unavailable, an in-memory fallback lasts for this page session; the account API still persists acknowledgement when available. With storage disabled and the API unavailable, refresh persistence cannot be guaranteed.

## Real feature destinations

| Feature | Destination |
| --- | --- |
| Input options | `/app/new`; the composer supports PDF, DOCX, legacy DOC, TXT, Markdown and CSV attachments, pasted text, and recorded voice notes. Transcription depends on the configured audio service. |
| Client forms | From an existing project analysis, stay on that analysis and scroll to Suggested Questions. From a project, open its overview; otherwise, open `/app/projects`. A persistent, dismissible hint explains how to open a chat analysis and create a form. Creating/managing forms requires a signed-in project owner. The preview makes no claim that clients require authentication or passcodes. |
| Version tracker | From a project, open `/app/p/<actual project ID>/versions`. Otherwise, open `/app/projects` and explain how to find Version History. Comparing requires two recorded versions. |

Previews are marked illustrative and never insert projects, forms or requirements. Destinations use the existing route context without inventing IDs.

## Publishing the next release

Add a `ProductUpdate` entry in `frontend/src/lib/productUpdates.ts`, with a unique ID, ISO publication date and feature metadata. Change `ACTIVE_RELEASE_ID` to that ID. Supported miniature previews are `inputs`, `clarifications` and `versions`; add another preview renderer when introducing a different feature. Route handling defaults to the configured route and can be extended in `featureDestination` when a new feature needs context. New release IDs get independent browser state and do not match the prior server acknowledgement. No database migration is needed for another release.

## Verification

```sh
cd frontend
npm run typecheck
npm run lint
npm run build
npm run test:updates
npm run test:mock
npm run test:version-tracker
npm run test:stream
cd ../backend
python -m pytest tests/test_auth.py -q -p no:cacheprovider
python -m pytest tests/test_platform.py tests/test_project_versions.py -q -p no:cacheprovider
```

The helper tests cover release/account/guest isolation, acknowledgement, saved steps, malformed/blocked storage and context-sensitive routes. The auth tests cover unauthenticated access, persistence, repeated acknowledgement, separate accounts, logout/login, future IDs, validation, and migration upgrade/downgrade.

`frontend/scripts/test-product-updates-browser.mjs` additionally exercises browser interactions against an isolated, running Chromium/Edge CDP session. Start a frontend with `VITE_USE_MOCK_API=false`, then run:

```sh
node scripts/test-product-updates-browser.mjs http://127.0.0.1:5174 http://127.0.0.1:9333
```

The script uses isolated synthetic API responses, creates no accounts/projects, and closes its test tab. It verifies auto-opening, step controls, resume, completion, early close, refresh, top-bar/profile reopening, keyboard wrapping, focus restoration, Escape, a 360px layout, real input navigation, separate accounts, failed acknowledgement and retry. Optionally pass a fourth argument for a mobile screenshot path.

Implementation verification passed: frontend typecheck, lint, production build, all four frontend test scripts, the browser suite, and 28 backend tests across auth, platform and project versions. The build still reports its advisory for a JavaScript chunk above 500 kB; backend tests report existing FastAPI lifecycle deprecation warnings. A live deployment database was not modified.
