# Version Tracker integration progress

Starting commit: `495f1fe`; implementation began in the `feature/version-tracker` worktree. All 15 requested phases have implementation and verification work. The user later requested a single commit on `main`; the worktree branch is fast-forwarded to `main` after verification. No push is performed.

## Phase record

1. Audited storage, Option B state, mutation paths, authorization, tests, and migration heads; documented the integration architecture.
2. Fixed the POST handler/service name collision and exercised the real HTTP API, retrieval, pagination, idempotency, and access checks.
3. Added compact validated `project_requirement_ledger` schema 1 snapshots with evidence, source references, relationships, and last meaningful event. Reserved the format from manual creation.
4. Added transaction owned canonical capture, project row locking, numbering, operation identity, and rollback tests. Manual creation retains its existing commit behavior.
5. Added semantic scope fingerprints, no-op suppression, an automatic pre-mutation baseline, and an explicit canonical checkpoint endpoint.
6. Added typed directional comparison, change, conflict, summary, and graph contracts.
7. Added stable ID, explicit supersession, and unique exact content matching. Superseded old and replacement new IDs form one revision change.
8. Added bounded local embedding/NLI matching with factual guards, configurable thresholds, top-k selection, timeout fallback, and uncertainty for ambiguous candidates.
9. Added directional common, added, removed, modified, clarified, superseded, rejected, and uncertain classification with before/after fields, evidence, flags, and explanations.
10. Added explicit ledger and evidence-gated semantic conflict detection, intentional revision reporting, and separate unresolved conflict counts.
11. Added deterministic graph nodes and edges from comparison results, with filtering by change type and valid endpoint checks.
12. Added authenticated compare API, bounded process cache, candidate/requirement limits, request body bound, and offline exact-comparison benchmark.
13. Wired capture into quick and project chat analyses, owner review, and the existing clarification application finalization transaction. Replays do not add versions.
14. Added digest/provenance checks, reserved manual fields, cross-project and authorization tests, rollback tests, and immutable history checks.
15. Added two-analysis Option B end-to-end and clarification end-to-end tests, docs, frontend handover, and scope audit.

## Environment and verification

- Baseline version tests: 5 passed. Focused integration tests during development: 47 passed, then 21 passed after clarification and comparison wiring. Final complete backend suite: **351 passed, 0 failed, 0 skipped, 5 warnings** with `ANALYSIS_PROVIDER=mock` and cache plugin disabled.
- Offline exact comparison benchmark on this machine: 20 requirements, mean 6.90 ms, p95 12.54 ms over 100 runs; 200 requirements, mean 40.61 ms, p95 63.35 ms over 20 runs. Synthetic snapshots; these timings do not measure database or real model inference.
- `alembic heads` reports two preexisting heads: `0014_clarification_applications` and `0014_project_context_reviewed`. No migration was introduced or applied. Resolving the existing migration heads remains a deployment coordination task.
- No PostgreSQL URL, `psql`, or Docker command is available in this environment. SQLite tests do not verify PostgreSQL row locks or concurrent write behavior.
- Local ONNX embedding and NLI model files are absent, so real model accuracy and latency were not evaluated. Fake model tests cover equivalence, unrelated subjects, numeric guards, ambiguity, timeout, and conflict candidates. No production accuracy metric is claimed.
- Clarification application finalization is present in this checkout and wired. Its full form publish, submit, review, apply, compare, and replay test passes on SQLite with deterministic mock providers.
- No frontend, input conversion, Whisper, or BriefVersion implementation files were modified. No secrets, model weights, or caches were added to tracked source.

## Commands

From the worktree's `backend` directory in this Windows environment:

```powershell
$env:ANALYSIS_PROVIDER='mock'
C:\Users\Dell\Projects\BriefReady\backend\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
C:\Users\Dell\Projects\BriefReady\backend\.venv\Scripts\alembic.exe heads
```

No new migration command is needed for this feature. An existing database must already have the `0012_project_versions` and `0013_project_requirement_ledger` migrations applied. The two unrelated `0014` heads need a coordinated migration plan before a single `alembic upgrade head` deployment command can be used.
