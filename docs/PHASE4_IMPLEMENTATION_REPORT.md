# Phase 4 implementation report

Date: 18 December 2026. Scope: local repository and development environment. The architecture diagram and code responsibilities are in `PHASE4_ARCHITECTURE.md`.

## 1. Repository findings before implementation

Phases 1–3 already provided offset-preserving segmentation, Gemini atomic extraction, regex/spaCy signals, an in-memory requirement ledger, optional ONNX retrieval and NLI, reverse coverage, bounded selective reconciliation, deadlines, caching, progress events, TOPSIS, Kahn sorting, MCDA, SQLAlchemy project/chat persistence, editable brief versions, and React views. The gaps were downstream keyword matching of excluded or unresolved scope, extraction questions unchanged after verification, a must-have list that admitted all confirmed features, uncalibrated confidence percentages in the UI, and project context that did not persist a canonical requirement snapshot.

## 2. Existing improvements preserved

The per-analysis ledger, evidence offsets, independent verification, bounded reconciliation, TOPSIS and standalone reranking, Kahn graph validation, MCDA and recipes, existing project/chat routes, historical analysis JSON, editable brief versions, and the light lavender visual system remain. The legacy `GeminiBrief` path remains for compatibility.

## 3. Files created and modified

| Area | Main files | Change |
| --- | --- | --- |
| Analysis | `analysis/scope.py`, `analysis/capabilities.py`, `analysis/clarification_integration.py`, `analysis/pipeline.py`, `analysis/render.py` | Scope gates, optional semantic capability and question matching, final-ledger outputs. |
| Project history | `analysis/identity.py`, `analysis/project_ledger.py`, `analysis/context.py`, `models.py`, `routes/platform.py`, migration `0013` | Stable IDs, evidence history, owner review, transactional project snapshot, project-derived outputs. |
| Engines/contracts | `engines/action_brief.py`, `engines/contracts.py`, `engines/technology.py`, `schemas.py`, `platform_schemas.py` | Requirement-linked blockers, generic tasks, conditional/preference labels, hard capability roles, additive API fields. |
| Frontend | `RequirementReview.tsx`, `requirementStatusCopy.ts`, `WorkspaceOverview.tsx`, `ActionPlan.tsx`, `ProjectContextPanel.tsx`, API/auth adapters, `types/api.ts`, `index.css` | Verification labels, scoped must-have list, user-authored brief label, project ledger and review controls. |
| Deployment/evaluation | `main.py`, `backend/Dockerfile`, `.dockerignore`, Phase 4 scripts, fixtures, tests, and docs | Readiness check, one-worker profiles, labelled evaluation and longitudinal benchmark. |

## 4. Final implemented architecture

The atomic analysis pipeline produces the final per-message ledger, which feeds brief rendering, clarification ranking, the action graph, and technology ranking. A project analysis then reconciles its records into a persisted project snapshot. The project endpoint derives current brief, questions, tasks, and stacks from that snapshot without another Gemini call. Historical run JSON and evidence are retained. The project view separates accepted, review, superseded, and rejected records.

## 5. Database and API changes

Migration `0013_project_requirement_ledger` adds `projects.requirement_ledger` with an empty JSON default, preserving existing projects and chats. Additive response fields include stable IDs, change types, task blocking/conditional/preference status, and brief-version origin. New routes are `GET /api/v1/projects/{id}/requirement-ledger`, `POST /api/v1/projects/{id}/requirement-ledger/{stable_id}/resolve`, and `GET /api/v1/ready`. Review decisions require project ownership, a supported current claim for acceptance, and the expected history length. No historical analysis rows are rewritten.

## 6. Frontend integration

The project context panel now shows accepted requirements, review items, questions, an action draft, technology suggestions, and a project brief from the snapshot. Owners can accept a supported proposed change or keep current scope. Existing per-analysis views and editing remain. Verification words replace raw confidence percentages. Saved manual brief edits are explicitly labelled as user-authored, and only supported mandatory positive capabilities enter the must-have list.

## 7. Model and deployment configuration

The local environment has neither `en_core_web_sm` nor ONNX Runtime, Tokenizers, or provisioned semantic assets. The lightweight Docker profile sets `SEMANTIC_MODE=off`; the optional semantic build provisions pinned quantized ONNX assets and runs with one worker. The image was not built or tested here because Docker is unavailable. Model revisions are pinned, while Python packages still use compatible ranges rather than a fully locked dependency set. Readiness checks configuration, database connectivity, and required model files, but cannot establish inference correctness or memory fit. Secrets remain external environment variables.

## 8. Benchmark datasets

`scripts/phase4_benchmark.json` contains 30 synthetic requests and 45 authored expected atomic records covering paraphrases, exclusions, multiple actions, conditions, deadlines, numbers, conflicts, unsupported assumptions, missing decisions, long email, PDF/transcript style text, follow-ups, scope changes, background, and non-web requests. Their labels are reviewable initial fixtures, not independently adjudicated ground truth. `scripts/phase4_longitudinal.json` contains seven linked conversations for incremental state and preservation checks.

## 9. Accuracy evaluation results

The extraction fixture validator found **30 cases, 45 expected records, and valid source evidence strings**. The evaluator implements reviewed-alignment extraction precision/recall/F1, attribute macro F1, evidence validity and grounding, contradiction detection accuracy, unsupported confirmed claim rate, omission precision/recall, and duplicate count with per-case errors. No complete live predictions or reviewed alignments exist, so those extraction accuracy values are **not measured**. The local deterministic longitudinal benchmark passed **7/7 scenarios**: reconciliation success **100%** and unrelated accepted-requirement preservation **100%** on this small synthetic fixture. These numbers do not establish generalization.

## 10. Latency and resource measurements

The seven local deterministic project reconciliations had median **0.94 ms** and P95 **5.07 ms** in the final Windows development run; an earlier run measured 1.32 ms and 3.11 ms respectively. These exclude Gemini, ONNX, database I/O, and network. Two live Gemini extraction requests using the configured model each hit the configured 18-second budget (18.015 s and 18.012 s). They failed, so they are **timeout observations, not successful latency measurements**. Token usage, full-pipeline median/P95, cold/warm inference, cache hit rate, and peak backend memory remain unmeasured. `summarize_phase4_telemetry.py` can summarize actual pipeline logs when available. There is no original-pipeline measurement to compare against.

## 11. Regression results

The final backend suite passed **301 tests** with `ANALYSIS_PROVIDER=mock` (6 warnings, including FastAPI deprecations and a pytest cache warning). The frontend production build and ESLint both passed. Migration and project-ledger tests cover old project/chat row preservation, unrelated requirement preservation, ambiguous changes, semantic paraphrases with a fake model, and owner accept/reject. The default-provider suite cannot start here because the spaCy English package is missing. Docker and deployment checks were not run.

## 12. Remaining defects and limits

Phase 4's quantitative acceptance targets are not verified. Local semantic thresholds need calibration against reviewed cases. Actual ONNX inference, deployed CPU/memory behavior, and live provider completion remain untested. The project endpoint recomputes cheap deterministic downstream engines on read rather than caching individual dependency invalidations. The original message still receives a full extraction and verification; there is no safe way to skip that for arbitrary new client text. The technology engine has mandatory role filtering but is not a complete solver for every budget, hosting, legal, scale, and team constraint. The legacy `GeminiBrief` path is still separate from atomic rendering.

## 13. Architectural deviations

Ambiguous changes remain in review if NLI is absent or uncertain; an owner must explicitly accept a supported change. This avoids treating every later contradiction as an authorized scope change. Project history uses a JSON snapshot plus immutable run JSON rather than a new requirement table, reducing migration and compatibility risk while retaining provenance. The 30-case dataset is an initial authored benchmark; the evaluator refuses to infer semantic matches from the production embedding model alone.

## 14. Next improvements

Collect real provider outputs, adjudicate gold alignments with a human reviewer, and calibrate thresholds. Measure the deployed semantic profile and lock Python dependencies. Add richer actor/capability structure, a broader hard-constraint catalogue, and dependency-aware caching of project outputs. Keep the project review workflow and evidence history as the authority for scope changes.

**Acceptance status:** functional integration and local regressions are in place. Phase 4 cannot be certified against the requested accuracy, latency, and deployment targets until successful live analyses, reviewed labels, and deployment measurements are available.
