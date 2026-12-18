# BriefReady V2 architecture — Phase 4

This describes the code as of 18 December 2026. The atomic path is the primary V2 pipeline. A legacy `GeminiBrief` path remains for historical response contracts.

```mermaid
flowchart TD
  A[Client text and reviewed project context] --> B[Normalize and segment with source offsets]
  B --> C[Gemini atomic extraction]
  B --> D[spaCy and regex factual signals]
  C --> E[Validated in-memory requirement ledger]
  D --> F[Deterministic grounding]
  E --> F
  F --> G[Optional embedding retrieval and NLI]
  G --> H[Reverse source coverage]
  H --> I[Bounded selective Gemini reconciliation]
  I --> J[Final per-analysis ledger]
  J --> K[Brief and must-have checklist]
  J --> L[Clarifications and TOPSIS]
  J --> M[Capability matching and Kahn task graph]
  J --> N[Technology recipes and MCDA]
  J --> O[Immutable analysis JSON and stable identity candidates]
  O --> P[Transactional project requirement snapshot]
  P --> Q[Cross-run semantic and NLI review signals]
  Q --> R[Owner review of ambiguous changes]
  R --> S[Project brief, questions, tasks and stacks]
```

## Source and verification

`analysis/segments.py` preserves source IDs and character offsets. Atomic records contain statement, category, `confirmed | unclear | missing` classification, modality, polarity, cited segment IDs, optional gap origin, and verification state. `build_ledger` quarantines duplicate IDs, invalid evidence, and inconsistent prohibited polarity. `public_requirements()` resolves original source quotes. Optional `stable_id` and `change_type` fields keep old saved JSON valid.

Gemini proposes atomic records and candidate questions. spaCy and regex independently find actions, entities, dates, quantities, and money. Exact fact and polarity checks take precedence over semantic scores. Embeddings retrieve candidate evidence; NLI tests entailment, contradiction, and neutrality. `hybrid_verification.py` checks actionable source clauses in reverse for potential omissions. Model scores are review signals, not calibrated probabilities.

Verification and coverage issues can trigger bounded selective reconciliation. `config.py`, `semantic_models.py`, and `cache.py` define shared deadlines, stage budgets, finalization reserve, CPU inference permits, and cache keys. Only successful complete responses are cached. `telemetry.py` emits JSON stage timings, provider attempts, revision counts, cache hits, and result status. Progress events report extraction, verification, reconciliation, and output completion.

## Downstream outputs

`render.py` places only supported confirmed commitments in scope sections. Exclusions, preferences, and conditional requirements have separate sections; pending, uncertain, unsupported, and contradicted claims require review. The generated objective is labelled as a summary. The frontend must-have list requires confirmed, supported, positive, mandatory features or deliverables. Brief versions after version one are labelled `user_authored`; manual edits are not labelled semantically verified.

`clarification_integration.py` combines extraction questions with deterministic questions for gaps, disputed claims, and potential omissions. Optional embedding deduplication requires the same linked decision and substantial lexical overlap. `clarifications.py` retains TOPSIS ranking over business impact, blocking, urgency, ambiguity, and rework risk. Its 0–1 criterion values are heuristic rubric values. Standalone reranking makes no Gemini call.

`capabilities.py` compares eligible requirements with task and technology descriptions using the optional local embedding runtime. Conservative phrase rules remain when embeddings are unavailable. Verification, polarity, and modality gate matches. Unmatched accepted capabilities receive a generic task. Tasks cite requirements and blocking questions, carry conditional and preference labels, and are ordered by Kahn's algorithm. Graph validation reports unknown or duplicate dependencies and cycles; blocked status propagates only along actual edges.

`technology.py` derives tags from accepted positive requirements, excludes auth components when accounts are prohibited, checks mandatory capability roles before ranking, and uses weighted MCDA for the remaining recipes. Recipes can add explicit auth, storage, or AI components; Node recipes can add Socket.IO for mandatory real-time capability. Unknown team familiarity contributes zero weight. Catalogue scores are heuristics, not measured performance. Tasks and stacks are recommendations, separate from client commitments.

## Incremental project intelligence

Migration `0013_project_requirement_ledger` adds a project JSON snapshot. Each stable requirement record stores current scope state, lifecycle (`active`, `review`, `superseded`, `rejected`), linked conflicts, and append-only evidence history. Historical `AnalysisRun` JSON remains immutable. Project writes lock the row and update affected records; unrelated accepted records persist. Subsequent Gemini calls receive bounded context from this snapshot instead of a naive union of old statements.

`identity.py` offers exact candidate IDs. `project_ledger.py` can reuse an ID for a paraphrase only when structured attributes, exact numeric constraints, embeddings, and bidirectional NLI support the relationship. An explicit change plus NLI contradiction can supersede an old record. Ambiguous changes stay in `review` when the semantic model is unavailable or evidence is insufficient. `POST /api/v1/projects/{id}/requirement-ledger/{stable_id}/resolve` lets an owner accept a supported change or reject it. Acceptance supersedes only linked conflicts; an expected history length prevents stale edits. The original evidence and reviewer action remain in history.

`GET /api/v1/projects/{id}/requirement-ledger` derives the current project brief, ranked questions, action graph, and stack candidates from accepted and review records without a Gemini call. The existing per-analysis response remains a view of the latest message. A new message still undergoes extraction and verification; project snapshot merging and deterministic downstream outputs are incremental. Project outputs currently recalculate the cheap deterministic engines on read rather than persisting dependency-level invalidation caches.

## Deployment and evaluation

`/api/v1/health` is liveness. `/api/v1/ready` checks provider configuration, database connectivity, and local semantic files when `SEMANTIC_MODE=required`; it is not an inference or memory test. `SEMANTIC_MODE=off` is the lightweight profile. `auto` reports degraded semantic verification when models cannot load. Models initialize lazily per process with one CPU worker each. The Dockerfile starts one application worker and can provision pinned ONNX assets at build time. See `PHASE4_DEPLOYMENT.md` and `semantic-verification.md`.

The 30-case extraction fixture contains 45 authored initial labels; they are reviewable but not independently adjudicated final ground truth. `evaluate_phase4.py` requires reviewed prediction-to-gold alignments. A separate seven-conversation fixture benchmarks local deterministic project reconciliation. `summarize_phase4_telemetry.py` summarizes real pipeline logs. The local environment lacks ONNX assets, and live provider requests timed out at the configured 18-second extraction limit, so production accuracy, successful end-to-end latency, cold-start time, and peak memory remain unmeasured.
