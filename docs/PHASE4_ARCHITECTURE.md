# BriefReady V2 architecture after Phase 4 integration

This describes the implemented code as of 18 December 2026. The legacy `GeminiBrief` path remains for historical provider contracts; the atomic path is the primary V2 route.

```mermaid
flowchart TD
  A[Client text and reviewed project context] --> B[Normalize and segment with source offsets]
  B --> C[Gemini atomic extraction]
  B --> D[spaCy and regex factual signals]
  C --> E[Validated in-memory requirement ledger]
  D --> F[Deterministic grounding checks]
  E --> F
  F --> G[Optional embedding retrieval and NLI]
  G --> H[Reverse source coverage]
  H --> I[Bounded selective Gemini reconciliation]
  I --> J[Final per-analysis ledger]
  J --> K[Deterministic brief and must-have checklist]
  J --> L[Clarifications and TOPSIS]
  J --> M[Scope-gated capability matching and Kahn task graph]
  J --> N[Scope-gated technology recipes and MCDA]
  J --> O[Analysis JSON and stable cross-run identities]
```

## Source evidence and ledger

`analysis/segments.py` preserves source IDs and character offsets. Atomic records contain a statement, category, `confirmed | unclear | missing` status, modality, polarity, cited segment IDs, optional gap origin, and verification state. `build_ledger` quarantines duplicate IDs, invalid evidence, and inconsistent prohibited polarity. `public_requirements()` resolves original source quotes. The public `ExtractedRequirement` adds optional `stable_id` and `change_type`; old saved JSON remains valid.

Gemini proposes atomic records and candidate questions. spaCy and regex independently find entities, actions, dates, quantities, and money. Exact fact and polarity checks take priority over semantic scores. Embeddings retrieve candidate source evidence. NLI tests entailment, contradiction, and neutrality. `hybrid_verification.py` also checks actionable source clauses in reverse for potential omissions. Raw model outputs are review signals, not calibrated probabilities.

Verification and coverage issues can trigger a bounded selective reconciliation call. The shared deadline, extraction and verification budgets, finalization reserve, model worker permits, and cache key are defined in `config.py`, `semantic_models.py`, and `cache.py`. Only successful complete responses are cached. `telemetry.py` records stage timings, provider attempts, revision counts, cache hits, and result status.

## Downstream outputs

`render.py` places only supported confirmed commitments in scope sections. Exclusions, preferences, and conditional requirements have separate sections. Pending, uncertain, unsupported, and contradicted claims appear for review. The generated objective is explicitly labelled as a summary. The frontend must-have list requires confirmed, supported, positive, mandatory feature or deliverable records. Saved brief versions after version one are labelled `user_authored` through the API and UI; edits are not claimed to be semantically verified.

`clarification_integration.py` merges extraction questions with deterministic questions for unclear or missing requirements, uncertain or disputed claims, and potential omissions. Each linked question cites requirement IDs where available. Lexical deduplication keeps questions tied to different decisions separate. `clarifications.py` retains TOPSIS ranking over business impact, blocking, urgency, ambiguity, and rework risk. Its 0–1 criteria are heuristic rubric values, not measured impact. Standalone reranking does not call Gemini.

`capabilities.py` uses the local embedding model to compare eligible requirements with cached task and technology descriptions. It is optional and deadline bounded. The action engine has conservative phrase rules when embeddings are absent. Polarity, modality, status, and verification gate matching. Unmatched accepted capabilities receive a generic task. Tasks cite requirements and blocking questions, carry conditional and preference labels, and are ordered by Kahn's algorithm. Graph validation reports unknown or duplicate dependencies and cycles; blocked status propagates only along graph edges. The API retains the ordered Actionable Draft representation.

`technology.py` derives tags only from accepted positive requirements, filters explicit authentication components when client scope excludes accounts, validates component sets, and filters candidates missing mandatory capability roles before weighted MCDA. Known recipes can add explicit auth, storage, or AI components, and Node recipes can add Socket.IO for mandatory real-time capability. Unknown team familiarity contributes zero weight. Catalogue criterion numbers are heuristic estimates, not benchmark measurements. Recommendations and tasks are implementation suggestions, not client commitments. Standalone MCDA reranking does not call Gemini.

## Project history and limits

Projects, chats, messages, analyses, and brief versions use SQLAlchemy and Alembic. Prior analysis JSON supplies bounded project context. `identity.py` reuses a stable UUID only when normalized statement, category, polarity, and modality match. A status change on that exact requirement is marked `clarified`. Similar changed wording is marked `possible_change` with a new identity for review. This conservative policy avoids automatic scope changes from embedding similarity or message order. Historical evidence remains in prior analysis runs. It does **not** yet implement a persistent merged project ledger, NLI adjudication of cross-run paraphrases, or selective cross-run recomputation. New analysis runs still recompute the current message pipeline. No migration was needed for optional response fields.

## Deployment and evaluation

`/api/v1/health` is liveness; `/api/v1/ready` checks database connectivity, provider configuration, and local semantic files when `SEMANTIC_MODE=required`. The latter is a file check, not a full inference or memory test. `SEMANTIC_MODE=off` is the lightweight option. `auto` degrades explicitly when local models are absent. Models are lazy, process-local ONNX instances with one CPU worker each; run one application worker unless target memory measurements justify more. Model IDs and limits are documented in `.env.example` and `semantic-verification.md`. Runtime does not download model assets.

The 30-case fixture in `scripts/phase4_benchmark.json` has 45 hand-labelled atomic records across software, non-web, exclusions, constraints, transcript/PDF style text, and changes. `evaluate_phase4.py` validates source evidence and requires human-reviewed prediction-to-gold alignments before reporting accuracy. `summarize_phase4_telemetry.py` summarizes actual pipeline log records. Current local tests lack a complete live-provider prediction set and deployment-host telemetry, so production accuracy, median/P95 latency, cold-start time, and peak memory remain unmeasured.
