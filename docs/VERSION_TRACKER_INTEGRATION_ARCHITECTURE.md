# Version Tracker Integration with Option B — Architecture

- **Starting commit:** `80373ae706e0c32d851bada2667a581c97b96a8d`
- **Branch:** `feature/version-tracker`
- **Alembic head:** `0014_clarification_applications` (no new migration required; reuses `project_versions` from `0012_project_versions`)

## 1. Existing Implementation & Mutation Audit

### Existing Version Infrastructure
- `backend/app/models.py`: `ProjectVersion` (`project_versions` table) with `(project_id, version_number)` and `(project_id, idempotency_key)` uniqueness constraints.
- `backend/app/project_versions.py`: `SnapshotCreateRequest`, `ProjectVersionService.create()`, `create_project_version()`, `to_detail()`, 512 KiB `MAX_SNAPSHOT_BYTES` limit.
- `backend/app/routes/project_versions.py`: `POST /api/v1/projects/{project_id}/versions`, `GET /`, `GET /latest`, `GET /{version_id}`. **Bug identified:** route handler `create_project_version` shadows the imported service `create_project_version`.

### Canonical Project Ledger Mutation Paths
1. `POST /api/v1/analyses/quick` (`quick_analysis` in `platform.py` when `project_id` is provided) -> **automatic snapshot capture**.
2. `POST /api/v1/projects/{project_id}/chats/{chat_id}/analyses` (`create_analysis` in `platform.py` when `project_id != "standalone"`) -> **automatic snapshot capture**.
3. `POST /api/v1/projects/{project_id}/requirement-ledger/{stable_id}/resolve` (`resolve_project_requirement_review` in `platform.py`) -> **automatic snapshot capture**.
4. `POST /api/v1/clarification-form/manage/{form_id}/submissions/{submission_id}/apply` (`apply_clarification_submission` in `clarification_form_integration.py`) -> **automatic snapshot capture** (present on base branch, wired in Phase 13).
5. Read-only operations (`GET /requirement-ledger`, `GET /knowledge`) and individual `BriefVersion` Markdown edits -> **no automatic `ProjectVersion` capture**.

## 2. Planned Subsystem Structure (`backend/app/version_tracking/`)

- `contracts.py`: Canonical snapshot schema (`project_requirement_ledger`, `schema_version=1`), comparison result contracts, change categories, match methods, conflict contracts, and graph node/edge contracts.
- `snapshots.py`: Canonical snapshot builder/validator, semantic state fingerprint, transaction-aware `capture_project_version(db, project, user_id, trigger, operation_id, source_metadata)`, baseline capture policy, and reserved format guard.
- `matching.py`: Deterministic stable-ID, supersession, and safe exact matching, plus bounded semantic matching (`get_semantic_models()`, `cosine()`).
- `comparison.py`: Directional `base -> target` comparison engine, change classification, deterministic explanations, and bounded comparison cache.
- `conflicts.py`: Contradiction and conflict detection distinguishing intentional revisions/supersessions from genuine unresolved contradictions.
- `graph.py`: Deterministic, bounded graph-ready node/edge/summary generator.

## 3. Planned APIs & Compatibility

- Fix `POST /api/v1/projects/{project_id}/versions` handler shadowing while preserving manual snapshot creation and legacy snapshot retrieval.
- Add `POST /api/v1/projects/{project_id}/versions/compare` (`{base_version_id, target_version_id, include_graph}`) with format compatibility checks, authorization before cache access, and read-only semantics.
- Existing `BriefVersion` remains strictly per-analysis-run Markdown revision history.

## 4. Known Limitations

- `SEMANTIC_MODE=off` or missing ONNX assets degrades semantic matching to exact `stable_id` + explicit supersession + deterministic checks, marking remaining unmatched pairs `uncertain`.
- Legacy manual snapshots remain retrievable but return an explicit unsupported-comparison response when passed to `/compare`.
