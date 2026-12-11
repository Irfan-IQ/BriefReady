# API contracts (foundation phase)

The API base URL is `http://localhost:8000`. JSON keys use `snake_case`; the TypeScript interfaces deliberately use the same keys. `backend/app/schemas.py` is the runtime validation source, `frontend/src/types/api.ts` mirrors it, and `shared/fixtures/` supplies cross-language examples. All offsets are zero-based character positions in the original `ClientInput.text`, with `start` inclusive and `end` exclusive. The quoted substring must equal `text[start:end]` and `source_id` must match the input.

## Implemented

### `GET /api/v1/health`

No authentication, database, or AI key required. Returns HTTP 200:

```json
{"status":"ok"}
```

FastAPI also exposes generated OpenAPI at `/openapi.json` and interactive docs at `/docs`.

## Reserved for the analysis phase

### `POST /api/v1/analyze`

This route is **not implemented yet**. It will accept `ClientInput` and return `AnalysisResponse`. No frontend call should be made to it during this phase. A future validation failure will use FastAPI's standard HTTP 422 response. Processing failures and authentication rules remain undecided.

Example request:

```json
{"text":"Build a modern website quickly.","source_id":"client_request","project_type":"software"}
```

The full example response is [`shared/fixtures/analysis-website.json`](../shared/fixtures/analysis-website.json). More sample inputs are in [`shared/fixtures/client-requests.json`](../shared/fixtures/client-requests.json).

## Shared model fields

| Model | Fields | Rules |
| --- | --- | --- |
| `ClientInput` | `text`, `source_id`, `project_type` | Original pasted text; `project_type` is `software`, `other`, or `unknown`. Defaults: `source_id=client_request`, `project_type=unknown`. |
| `RequirementStatus` | `confirmed`, `unclear`, `missing` | Confirmed and unclear items cite original text; missing decisions have no evidence. |
| `SourceEvidence` | `source_id`, `quote`, `start`, `end` | Offset interval is half-open: `[start, end)`. |
| `ExtractedRequirement` | `id`, `category`, `statement`, `status`, `confidence`, `evidence` | Category: `deliverable`, `feature`, `constraint`, `deadline`, `responsibility`, `other`. Confidence is 0–1, expressing confidence in the status decision. |
| `ExtractorResult` | `extractor`, `requirements`, `warnings` | Extractor is `gemini`, `spacy`, or `regex`; raw per-extractor findings may overlap. |
| `ClarificationQuestion` | `id`, `question`, `priority`, `requirement_ids` | Priority 1 is highest; allowed range 1–3. |
| `ActionTask` | `id`, `title`, `description`, `priority`, `depends_on`, `requirement_ids` | `depends_on` lists task IDs. Task dependencies should form a DAG. Priority 1 is highest. |
| `TechnologyStackCandidate` | `id`, `name`, `rationale`, `score`, `criterion_scores`, `requirement_ids` | Score is 0–100 or `null` if unranked. `criterion_scores` holds future MCDA component scores; candidates are suggestions, never client facts. |
| `AnalysisResponse` | `analysis_id`, `input`, `requirements`, `extractor_results`, `questions`, `tasks`, `stack_candidates`, `brief_markdown` | `requirements` contains reconciled findings. Brief prose may assert only confirmed details; unresolved items belong under “To be confirmed.” |

IDs are stable within one response. `requirement_ids` refer to reconciled requirements. `tasks` and `stack_candidates` may be empty; non-software projects generally have no stack candidates. Future analysis code must verify cross-references, evidence text, and acyclic task dependencies before returning a response.
