# Claude-style composer flow — scope & decisions

Captured at the start of a multi-phase refactor to remove the project-first /
chat-first friction. Phases 2–5 implement this note; do not revisit decisions
here without updating this file in the same change.

## Goal

Match Claude's pattern: the user starts typing immediately. Project and chat
are created lazily on first submit, derived from the message itself. Existing
projects and chats remain navigable; nothing is deleted from the data model.

## User-visible flow

1. `/app` (home) renders a hero **ChatComposer** on top and a **Recent projects**
   grid below. No upfront "New project" form on the primary path.
2. Pasting into the composer and submitting creates a new project *and* a new
   chat, runs the analysis, and navigates to
   `/app/p/:projectId/c/:chatId/r/:runId`.
3. `/app/p/:projectId` renders the same ChatComposer. Submitting creates a new
   chat under that project, runs the analysis, and navigates to the run.
4. `Conversation.tsx` keeps its current shape for follow-up runs inside an
   existing chat.
5. Both pages expose a small, unobtrusive escape hatch:
   - Home: **New empty project** link opens a name-only modal.
   - Project: **New blank chat** link in the conversation list.

Mock mode and guest mode use the same code paths through `guestStore` /
`mockApi`; no visible behavioural divergence.

## Naming rule (auto-derived titles)

Applied identically on server and in the guest store so the same input
produces the same label in both modes.

1. Trim the pasted text, collapse internal whitespace to single spaces.
2. Take the first 60 characters.
3. Cut at the last whitespace boundary ≤ 60 (so no mid-word truncation).
4. Strip a trailing `.,:;!?-—` run.
5. Fallbacks: empty / whitespace-only input → `"Untitled project"` for
   projects, `"New chat"` for chats.

Projects and chats start with the same text-derived title. The analysis response
includes `chat_title`, generated in the Gemini extraction call when available.
New chats adopt that short summary after their first analysis; later analyses
leave the chat title unchanged. Without Gemini, a lightweight keyword extractor
uses the request topic and nearby terms to make a short title offline.

## API contract (Phase 2)

One new authenticated route, no change to existing routes:

```
POST /api/v1/analyses/quick
```

Request body:

```json
{
  "project_id": "uuid | null",
  "chat_id":    "uuid | null",
  "input":      ClientInput,
  "request_token": "string (1–128 chars)"
}
```

Semantics:

- `project_id` omitted → create a project owned by the current user, name
  derived from `input.text` by the rule above.
- `project_id` given → must belong to the current user; 404 otherwise.
- `chat_id` omitted → create a chat under the resolved project, title derived
  from `input.text`.
- `chat_id` given → must belong to the resolved project; 404 otherwise.
- Run `analyze()` exactly as `POST /api/v1/projects/{id}/chats/{id}/analyses`
  does today (provider dependency injection, same schema, same evidence spans).
- Persist the run and its first `BriefVersion` in the same transaction.

Response body:

```json
{
  "project_id": "uuid",
  "chat_id":    "uuid",
  "created_project": true | false,
  "created_chat":    true | false,
  "run":             AnalysisRun
}
```

### Idempotency

`request_token` is required and scoped to `(user_id, request_token)`. A replay
within 10 minutes returns the same `{project_id, chat_id, run}` without
side-effects. A new persistent table `quick_analysis_tokens` stores
`(user_id, token, project_id, chat_id, run_id, created_at)`. GC rows older
than 24h on next write; no background job required.

### Guest / mock parity

`guestStore.quickAnalysis()` and `mockApi.quickAnalysis()` implement the same
contract against localStorage / in-memory fixtures. Idempotency uses the same
`(scope, request_token)` key within that store.

## Frontend shape

- New `components/ChatComposer.tsx`: textarea (autogrow deferred to Phase 5),
  project-type picker, source tabs lifted out of `Conversation.tsx` (Paste /
  Gmail / PDF-soon / Voice-soon), submit button, inline error banner.
- Home and Project pages both mount `<ChatComposer scope="home" | "project" />`.
- On submit the composer calls `api.quickAnalysis(...)` and resolves to
  `{ projectId, chatId, runId }`, then the caller navigates.
- `request_token` is generated in the composer with `crypto.randomUUID()` per
  attempt and reused on retry for the same text so double-clicks don't
  double-create.

## Non-goals (Phase 2–4)

- No change to `AnalysisRun`, `BriefVersion`, or evidence contracts.
- No change to the Gmail integration surface. Gmail imports keep their own
  path; the composer's Gmail tab reuses the existing import call and then
  navigates the same way.
- No streaming UI, no autogrow textarea, no keyboard shortcuts. Those are
  Phase 5.
- No deletion of `Conversation.tsx`; it remains the second-and-later run view.

## Risks / open questions

- Title derivation is lossy; users may want to rename immediately. Rename UI
  exists already — Phase 4 adds a visible hint on the first navigation.
- `quick_analysis_tokens` grows unbounded if the GC-on-write path is never hit;
  acceptable for the current scale but flag in Phase 2 PR.
- A user who already has a project and pastes on the home composer gets a
  *new* project each time. That matches Claude and is intentional; power users
  who want to add to an existing project use the project page composer.
