# Phase 3 implementation report

## Repository findings

The live provider already used the Phase 2 atomic extraction schema and an immutable source segment map. Local verification already combined deterministic checks, bounded ONNX embedding and NLI workers, and reverse coverage. The repository also had credential rotation with project quota detection, a bounded 15 minute in-process cache that refreshes analysis IDs, structured stage telemetry, and a synchronous analysis API. The old `GeminiBrief` path still used whole-brief revision and remains for compatibility with older callers and tests. The existing `/api/v1/analyze/stream` endpoint emitted only a start and final frame.

## Execution flow

1. Normalize and segment source text, start one extraction call and local source checks.
2. Validate the atomic ledger, run deterministic and semantic verification, and render only qualified claims.
3. Route contradicted or unsupported claims and actionable omissions into one compact reconciliation request. Accepted claims are locked.
4. Validate each returned operation against authorized IDs, evidence, duplicates, and conflicts. Reverify the whole candidate ledger and keep a patch only when the changed claim is supported and no accepted claim changes.
5. Generate secondary outputs from the final ledger and return `complete`, `degraded`, or `mock`.

The request contains disputed IDs, statements, findings, cited source segments, omission clauses, and brief accepted references. It does not contain the generated brief. Example:

```json
{"disputed":[{"id":"R002","statement":"Budget is $7,000.","evidence_ids":["S003"],"finding":"budget differs from cited evidence","state":"contradicted"}],"omissions":[{"segment_id":"S002","clause":"Staff can update inventory"}],"evidence":[{"id":"S002","text":"Staff can update inventory."},{"id":"S003","text":"Budget is $5,000."}],"accepted":[{"id":"R001","statement":"Customers can browse products.","modality":"required"}]}
```

Example response:

```json
{"operations":[{"operation":"update","requirement_id":"R002","statement":"Budget is $5,000.","evidence_ids":["S003"]},{"operation":"add","omission_segment_id":"S002","statement":"Staff can update inventory.","category":"feature","status":"confirmed","modality":"required","polarity":"positive","evidence_ids":["S002"]}]}
```

## Deadline and retry policy

One monotonic 25 second default analysis deadline caps extraction, verification, optional reconciliation, and secondary outputs. Extraction has an 18 second stage budget; optional reconciliation has 5 seconds and starts only when the 1 second finalization reserve remains. One batch is attempted by default. Gemini SDK retries are disabled per call; the credential manager permits at most two attempts and rotates only for credential-specific authentication or throttling. Project quota, provider overload, and network failures do not trigger key rotation. SDK HTTP timeout is passed in milliseconds. Local thread work uses a four-slot pool whose permits remain occupied until underlying work actually exits after cancellation. ONNX workers retain their own bounded single-worker pools.

## Cache and context

The final response cache is bounded to 128 entries with a 15 minute TTL, keyed by source text and origin, project context and type, scope, model, and relevant pipeline and semantic settings. Cached responses get fresh analysis IDs. Concurrent identical scoped requests in one process share a running task. Mock and failed results are not cached. Source embeddings retain their existing bounded model-versioned cache. Historic project context is compacted into provenance-aware requirements and questions with a 12,000 character cap; prior generated Markdown is withheld because it is not client evidence. The payload reports truncation.

## Partial failures and delivery

Initial extraction failure raises an explicit service error; no synthetic brief is returned. Verification, reconciliation, and secondary output failures preserve the extracted ledger and produce qualified `degraded` results with warnings and stage details. Mock results are explicitly marked `mock`. The stream endpoint emits ordered source, extraction, verification, reconciliation, output, and terminal events, followed by the existing `result` and `done` frames. The verification event contains a qualified brief and verification state so clients can display it before optional reconciliation completes. The synchronous endpoint remains unchanged.

## Files

- Added: `backend/app/analysis/reconciliation.py`, `backend/app/analysis/local_workers.py`, `backend/scripts/benchmark_analysis_models.py`, `backend/tests/test_reconciliation_phase3.py`.
- Updated: analysis pipeline, provider, manager, context, renderer, legacy feedback worker, application stream route, settings, and `backend/.env.example`.

## Verification and deployment

`ANALYSIS_PROVIDER=mock` with `python -m pytest tests -q --disable-warnings --maxfail=1`: **284 passed**. The frontend production build also passed. The live benchmark used two representative prompts on `gemini-3.8-flash` and `gemini-3.5-flash`; all four calls reached the 18 second extraction limit, so it cannot establish a quality or speed comparison. No model was switched. The configured model identifier is listed in Google's model documentation, and the Python SDK documents `HttpOptions.timeout` in milliseconds and `HttpRetryOptions.attempts=1` as no SDK retries.

Set `ANALYSIS_DEADLINE_SECONDS`, `ANALYSIS_EXTRACTION_BUDGET_SECONDS`, `ANALYSIS_VERIFICATION_BUDGET_SECONDS`, `ANALYSIS_RECONCILIATION_BUDGET_SECONDS`, and `ANALYSIS_FINALIZATION_RESERVE_SECONDS` for deployment measurements. The example environment sets `GEMINI_MAX_RETRIES=2`, `GEMINI_REQUEST_TIMEOUT_SECONDS=18`, and `GEMINI_TOTAL_TIMEOUT_SECONDS=25`; these defaults should be tuned from actual warm provider latency. The current frontend continues to use persisted synchronous project routes, so the new stage stream is available to API clients but is not yet consumed by the project composer. In-process deduplication and caching do not span multiple workers or survive restarts. No persistent analysis job queue was added.
