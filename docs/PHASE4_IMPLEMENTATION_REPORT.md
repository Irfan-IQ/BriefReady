# Phase 4 implementation report

Date: 18 December 2026. Scope: local repository and development environment.

## Repository findings and preserved work

Phases 1–3 had offset-preserving segmentation, atomic extraction, in-memory ledger, regex/spaCy checks, optional ONNX embedding and NLI verification, reverse coverage, bounded selective reconciliation, shared deadlines, caching, progressive events, TOPSIS, Kahn's sort, MCDA, SQLAlchemy project/chat persistence, editable brief versions, and React views. The atomic path still exposed extraction questions without post-verification additions. Action task matching and technology tags used broad keywords, including unresolved or excluded scope. The must-have list admitted every confirmed feature regardless of polarity or verification. The UI displayed an uncalibrated confidence percentage. These were the main integration gaps.

Existing engine contracts, Kahn ordering, MCDA weights, recipes, frontend layout, evidence cards, projects, chats, historical run JSON, and brief editing were retained.

## Changes

| Area | Files | Result |
| --- | --- | --- |
| Scope and brief | `analysis/scope.py`, `analysis/render.py`, `engines/action_brief.py`, `engines/technology.py` | Supported commitments gate confirmed scope, tasks, and technology tags; explicit exclusions stay visible. |
| Clarifications | `analysis/clarification_integration.py`, `analysis/pipeline.py` | Extraction questions are combined with gap, review, and omission questions, then ranked with existing TOPSIS. |
| Tasks and stack | `analysis/capabilities.py`, `engines/contracts.py`, `engines/action_brief.py`, `engines/technology.py` | Optional embeddings suggest capabilities; phrase fallback, generic unmatched tasks, requirement-linked blockers, conditional/preference labels, and mandatory capability role filtering operate without an extra Gemini call. |
| History | `analysis/identity.py`, `schemas.py`, `routes/platform.py` | Exact repeated commitments receive stable IDs; changed similar wording is flagged for review in saved JSON. |
| Frontend | `RequirementReview.tsx`, `WorkspaceOverview.tsx`, `ActionPlan.tsx`, `types/api.ts`, `index.css` | Verification text replaces raw confidence percentages; must-have list and task labels respect scope; edited briefs are labelled as user-authored. |
| API/deployment | `platform_schemas.py`, `main.py` | Brief version `origin` and `/api/v1/ready` added. No database migration was needed. |
| Evaluation | `scripts/phase4_benchmark.json`, `scripts/evaluate_phase4.py`, `scripts/summarize_phase4_telemetry.py`, `tests/test_phase4_integration.py` | 30 reviewable cases, 45 gold requirements, reviewed-alignment evaluator, telemetry summarizer, and integration regressions. |

The final per-analysis architecture and role of each model are in `PHASE4_ARCHITECTURE.md`.

## Measurements and validation

The benchmark validator measured **30 cases and 45 labelled requirements** with all gold evidence strings present in their source text. No complete live-provider predictions and reviewed alignments are available, so extraction precision/recall/F1, classification macro F1, omission metrics, and contradiction accuracy are **not measured**. The evaluator requires a reviewed `predicted_id → gold_index` map and prints per-case errors rather than relying on the production embeddings to grade themselves. Reconciliation success and accepted-requirement preservation require a separate linked longitudinal dataset; the current fixture cannot validly measure them.

The previous full local backend run with `ANALYSIS_PROVIDER=mock` passed **290 tests**. Focused tests after the semantic addition passed **23/23**, and the frontend production build passed. A final full backend run was started after the last changes; use its result rather than the earlier count when deciding readiness. A default-provider full run failed because this environment lacks `en_core_web_sm`; this is an environment dependency listed in `backend/requirements.txt`, not a successful live-provider test.

No production latency, cold/warm request latency, P95, token usage, cache hit rate, or peak memory was measured in this session. `summarize_phase4_telemetry.py` accepts real `pipeline_run` logs to report stage medians/P95 and status distribution. Catalogue scores and TOPSIS criterion values remain heuristics, not measured technology performance or calibrated certainty.

## Deployment and API

`SEMANTIC_MODE=auto` permits explicit degraded verification. `SEMANTIC_MODE=off` is the lightweight configuration; `required` needs provisioned ONNX files. The readiness endpoint checks provider configuration, database connectivity, and semantic asset presence when required. It does not prove model inference or production memory fit. Models initialize lazily per process with bounded CPU workers. Use one application worker until host measurements support more. No credentials were added to source files or output.

`ExtractedRequirement.stable_id` and `change_type`, `ActionTask.blocked`, `blocked_reason`, `conditional`, and `preference`, and `BriefVersionRead.origin` are additive JSON fields. Historical analysis records remain valid; `BriefVersionRead.origin` derives from version number. No migration changed project or chat tables.

## Remaining defects and deviations

Phase 4 is **not complete** against the full acceptance criteria. Stable identities currently merge only exact normalized statements with matching category, polarity, and modality. Similar claims are flagged, but cross-run NLI adjudication, authorized supersession, a persistent merged project ledger, and selective downstream recomputation are not implemented. Existing project knowledge still passes bounded prior context to Gemini and performs a full analysis for each new message. These conservative choices avoid silently treating a contradiction as an authorized scope change.

Semantic capability thresholds have not been calibrated on the new benchmark, and local ONNX assets were unavailable for a measured semantic run. Clarification deduplication is lexical; semantic deduplication with decision-boundary safeguards remains. The technology engine filters explicit auth components for account exclusions, but it does not yet have a complete hard-constraint solver for every deployment, budget, scalability, and team requirement. The action graph reports dependency errors but still removes unknown and self dependencies to preserve its established endpoint behavior. The per-analysis ledger is canonical for the atomic path, while the legacy `GeminiBrief` path has a separate rendering flow.

Next work: collect reviewed live outputs and deployment telemetry; calibrate semantic thresholds; add cross-run labelled conversations and an explicit review workflow for scope changes; persist a project-level ledger with evidence history and transactional selective recomputation; then implement comprehensive hard-constraint compatibility checks for stack ranking.
