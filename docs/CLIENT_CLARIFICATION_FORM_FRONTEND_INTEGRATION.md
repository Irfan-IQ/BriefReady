# Frontend Integration Handover

Option B integration is complete on the backend. Follow this 16-step workflow in the frontend:

1. **Display ranked clarification questions:** Read `questions` from `GET /api/v1/projects/{project_id}/requirement-ledger` or `AnalysisResponse.questions` (including optional `answer_spec`).
2. **Request suggested form definitions:** Call `POST /api/v1/clarification-form/projects/{project_id}/suggestions` to preview validated `question_type`, `options`, `validation_config`, `provenance`, `ledger_fingerprint`, and `proposed_brief_summary`.
3. **Allow developer editing and selection:** Let the developer pick questions, filter `blocking_only`, edit text/type/options, and explicitly decide whether to include `proposed_brief_summary`.
4. **Generate draft:** Call `POST /api/v1/clarification-form/projects/{project_id}/generate` with `expected_ledger_fingerprint` to create an editable `draft` form.
5. **Publish using existing endpoint:** Call `POST /api/v1/clarification-form/manage/{form_id}/publish` (if substantive edits were made to a generated question, call `POST /manage/{form_id}/questions/{question_id}/confirm-linkage` first).
6. **Copy share URL:** Display the one-time `public_token` / `share_url` returned by publish or `rotate-token`.
7. **Render public form:** Fetch `GET /api/v1/clarification-form/{token}` and render inputs for `single_choice`, `multiple_choice`, `short_text`, `long_text`, `number`, `date`, and `boolean` (including `__other__` and `__unsure__` when enabled).
8. **Submit answers:** Call `POST /api/v1/clarification-form/{token}/submit` with a client-generated `idempotency_key`.
9. **Retrieve developer response view:** Call `GET /api/v1/clarification-form/manage/{form_id}/submissions` and `GET .../{submission_id}`.
10. **Review responses:** Call `PATCH /api/v1/clarification-form/manage/{form_id}/submissions/{submission_id}/review` with `review_status: "reviewed"` and optional `developer_note`.
11. **Preview selected answer application:** Call `POST /api/v1/clarification-form/manage/{form_id}/submissions/{submission_id}/apply-preview` to inspect linked requirements, stale-link warnings, and `ledger_fingerprint`.
12. **Apply selected answers:** Call `POST /api/v1/clarification-form/manage/{form_id}/submissions/{submission_id}/apply` with `question_ids`, a fresh `request_token`, and `expected_ledger_fingerprint`.
13. **Display processing status:** Poll or read `GET /api/v1/clarification-form/manage/{form_id}/submissions/{submission_id}/application` if needed on network retry.
14. **Retrieve updated project ledger:** Read `project_outputs` from the apply response or `GET /api/v1/projects/{project_id}/requirement-ledger`.
15. **Display updated brief, open questions, and downstream outputs:** Render updated `brief_markdown`, remaining `questions`, `tasks`, and `stack_candidates`.
16. **Display requirements needing review:** Surface `requirements_needing_review` and `lifecycle == "review"` items with `POST /api/v1/projects/{project_id}/requirement-ledger/{stable_id}/resolve`.
