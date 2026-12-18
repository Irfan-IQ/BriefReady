# Client Clarification Form Integration with Option B — Architecture

## 1. Current Implementation Audit

### Option B Analysis Pipeline
- `backend/app/analysis/pipeline.py`: `analyze()` runs normalization, `segment_source()`, Gemini `AtomicExtraction` (or `MockGeminiProvider`), `build_ledger()`, deterministic `verify_brief()`, hybrid `verify_ledger()`, bounded `reconcile()`, `final_questions()`, `deduplicate_semantically()`, `rank_clarifications()` (TOPSIS), `generate_action_brief()`, and `rank_candidates()` (MCDA).
- `backend/app/analysis/identity.py`: `assign_stable_ids()` assigns deterministic UUID5 `stable_id`s to `ExtractedRequirement` items after `analyze()` completes.
- `backend/app/analysis/project_ledger.py`: `update_project_ledger()` reconciles new `AnalysisResponse.requirements` into `Project.requirement_ledger` (list of `ProjectRequirementRecord` JSON dicts with `stable_id`, `requirement`, `lifecycle` in `{"active", "review", "superseded", "rejected"}`, `review_reason`, `superseded_by`, `conflicts_with`, `history`) and returns `(snapshot, warnings, remap)` where `remap` maps local `req.id -> final stable_id`.
- `backend/app/analysis/project_ledger.py`: `project_outputs()` recomputes `requirements`, `questions` (via `generate_questions()` + `project-review-{stable_id}` conflict questions + `rank_clarifications()`), `tasks`, `stack_candidates`, and `brief_markdown` deterministically from `Project.requirement_ledger`.
- `backend/app/analysis/scope.py`: `accepted(req)` requires `req.status == CONFIRMED` and `verified(req)` (`not req.verification or req.verification.get("state") == "supported"`).
- `backend/app/analysis/context.py`: `build_knowledge_from_ledger()` builds bounded `ProjectKnowledge` from `Project.requirement_ledger` for subsequent analyses.

### Client Clarification Form Subsystem
- `backend/app/models.py`: `ClarificationForm`, `ClarificationFormQuestion`, `ClarificationFormSubmission`, `ClarificationFormAnswer` (migrations `0010_clarification_forms`, `0011_clarification_submission_limits`; current Alembic head: `0013_project_requirement_ledger`).
- `backend/app/clarification_forms.py`: `QuestionType` (`single_choice`, `multiple_choice`, `short_text`, `long_text`, `number`, `date`, `boolean`), `OptionDefinition`, `ValidationConfig`, `QuestionDefinition`, `validate_answer()` (normalizing choice answers to `{"selected": [...], "other_text": ...}` including `"__other__"` and `"__unsure__"`).
- `backend/app/routes/clarification_form.py`: authenticated CRUD/publish/rotate/close/revoke/submission-review endpoints and token-gated public `GET /{token}` and `POST /{token}/submit` (with `Cache-Control: no-store`, rate limiting, and submission idempotency).

### Persistence & Authorization in `platform.py`
- `backend/app/routes/platform.py`: router-level `Depends(current_user_required)` and `Depends(_guard_gmail_project)`.
- `create_analysis()` loads project context, releases the DB transaction (`db.rollback()`) before remote `analyze()`, reacquires `Project` row lock (`with_for_update()`), calls `_save_project_requirement_ledger()`, and persists `Message`, `AnalysisRun`, and `BriefVersion(version=1)`.

---

## 2. Integration Boundaries & Relevant Gaps

Create `backend/app/clarification_form_integration.py` as the dedicated adapter between Option B and the generic clarification form subsystem (distinct from `app/analysis/clarification_integration.py`).

### Identified Gaps Addressed by Integration
1. **No structured answer spec on `ClarificationQuestion`**: `ClarificationQuestion` only has `suggested_format: str | None`. Phase 2 adds an optional `answer_spec` (`ClarificationAnswerSpec`) compatible with `QuestionType`, `OptionDefinition`, and `ValidationConfig`.
2. **`project_outputs()` drops generated `answer_spec`s**: `project_outputs()` regenerates questions via `generate_questions()`. Phase 2 ensures deterministic `answer_spec`s on template/review questions and optional bounded batch enrichment.
3. **Untrusted `source_metadata` & edit drift**: `FormCreate`/`QuestionCreate` accept client-supplied `source_metadata`, and `update_question()` preserves it across edits. Phase 3 separates trusted server-generated provenance (protected namespace / stripped from manual input) and marks provenance as needing review on substantive edits (wording, type, options), while leaving reordering untouched.
4. **No durable answer-application tracking**: `ClarificationFormSubmission.review_status` only tracks human review (`reviewed`/`unreviewed`). Phase 5 adds `ClarificationFormApplication` (migration `0014`) to track selected answers, idempotency keys, processing leases, resulting `analysis_run_id`, and outcomes.
5. **Line-based `segment_source()` splits Q&A pairs**: Naïve concatenation of `Question: ... / Client answered: ...` can separate a boolean `No` or number from its question. Phase 6 builds a canonical structured source (`source_id = "clarification:<application_id>"`), an auditable answer manifest, and answer-aware `SourceSegment`s.
6. **Missing-decision placeholder reconciliation**: `update_project_ledger()` may not match `"The budget has not been specified."` with `"The maximum project budget is INR 50,000."`. Phase 7 adds a conservative clarification-aware reconciliation adapter using verified question provenance.
7. **`scope.accepted()` legacy exception**: Clarification-derived requirements must satisfy explicit verification (`verification.state == "supported"`), never relying on the `verification is None` legacy fallback.
8. **Gmail project guard**: Integration endpoints must enforce both `Project.user_id == current_user.id` and `_guard_gmail_project`.

---

## 3. Planned Contracts, APIs, and Migration

### Structured Question Contract (Phase 2)
- Optional `answer_spec: ClarificationAnswerSpec | None = None` on `ClarificationQuestion`:
  - `question_type`: `single_choice | multiple_choice | short_text | long_text | number | date | boolean`
  - `options`: `list[ClarificationOptionSpec]` (`id`, `label`)
  - `validation_config`: `ClarificationValidationSpec` (`allow_other`, `allow_unsure`, `unit`, `minimum`, `maximum`, `min_date`, `max_date`, `min_length`, `max_length`, `min_selections`, `max_selections`)

### Provenance Contract (Phase 3)
- Server-only `provenance` block (versioned `schema_version: 1`) storing `source_type` (`"project_ledger" | "analysis_run"`), `project_id`, `analysis_run_id`, `source_question_id`, `stable_requirement_ids`, `requirement_revisions` (`stable_id`, `history_length`, `fingerprint`), `ambiguity`, `blocking`, `linkage_status` (`"verified" | "needs_review" | "unlinked" | "stale"`), and frozen `original_snapshot`.
- Stripped from public `PublicQuestionResponse` and protected against client forgery in manual `FormCreate`/`QuestionCreate`.

### Integration Endpoints (Phases 4 & 8)
Under `/api/v1/clarification-form` (authenticated developer + Gmail guard):
- `POST /projects/{project_id}/suggestions` — preview validated Option B question suggestions + `answer_spec` + provenance + `ledger_fingerprint`.
- `POST /projects/{project_id}/generate` — atomically create an editable `ClarificationForm` draft from selected suggestions (revalidating against current ledger/run).
- `POST /manage/{form_id}/submissions/{submission_id}/apply-preview` — deterministic preview of selected persisted answers, linked requirements, and stale/uncertainty warnings.
- `POST /manage/{form_id}/submissions/{submission_id}/apply` — claim durable application attempt, convert answers to traceable evidence, run Option B `analyze()` + verification + clarification reconciliation, persist `Message` + `AnalysisRun` + `BriefVersion` + updated `Project.requirement_ledger`, and return structured outcomes + updated `project_outputs()`.
- `GET /manage/{form_id}/submissions/{submission_id}/application` — retrieve latest/specific application status and result.

### Database Migration (Phase 5)
- `0014_clarification_applications` (down_revision: `0013_project_requirement_ledger`):
  - Table `clarification_form_applications` with `id`, `submission_id` (FK `clarification_form_submissions.id`), `form_id` (FK `clarification_forms.id`), `project_id` (FK `projects.id`), `requested_by_user_id` (FK `users.id`), `selected_question_ids` (JSON), `status` (`processing | completed | failed`), `idempotency_key`, `selection_fingerprint`, `ledger_baseline_fingerprint`, `attempt_id`, `lease_expires_at`, `resulting_analysis_run_id` (FK `analysis_runs.id`), `result_summary` (JSON), `evidence_manifest` (JSON), `failure_code`, `created_at`, `completed_at`.
  - Unique constraints for `(submission_id, idempotency_key)` and partial/application uniqueness preventing duplicate completed applications per submission.

---

## 4. Evidence Lifecycle & Authorization Boundaries

- **Evidence lifecycle**: `Persisted ClarificationFormAnswer` -> `Developer Review (reviewed)` -> `Explicit Selection in Apply` -> `Answer Normalization (published option labels, false/zero preserved, __unsure__/empty excluded)` -> `Canonical Source (clarification:<application_id>) + Manifest + Answer-Aware Segments` -> `Option B analyze() + Hybrid Verification` -> `Clarification Reconciliation into Project.requirement_ledger` -> `project_outputs()`.
- **Authorization**: Public endpoints (`GET /{token}`, `POST /{token}/submit`) remain token-only, never trigger Gemini/analysis, and never expose `provenance`, `stable_id`, `developer_note`, or `application` state. All integration endpoints require authenticated developer ownership + Gmail project access check.
