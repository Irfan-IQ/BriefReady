# Option B Pipeline Integration

The Client Clarification Form subsystem is integrated with Option B through `backend/app/clarification_form_integration.py` while keeping `backend/app/clarification_forms.py` independent of analysis schemas:

```text
Option B (project_outputs / AnalysisRun)
   -> ClarificationQuestion + answer_spec (Phase 2)
   -> build_form_suggestions() + QuestionProvenance (Phases 3-4)
   -> ClarificationForm draft -> publish -> public submit -> developer review

Reviewed ClarificationFormSubmission
   -> claim_submission_application() (Phase 5)
   -> build_clarification_source_bundle() + answer-aware SourceSegments (Phase 6)
   -> analyze() + hybrid verification + reconcile_clarification_into_ledger() (Phase 7)
   -> atomic Message + AnalysisRun + BriefVersion + Project.requirement_ledger + project_outputs()
```

- Manual forms without `_integration_provenance` continue to work unchanged.
- Public endpoints never trigger Gemini, never mutate project state, and never expose `provenance`, `stable_id`, or `developer_note`.
- See `docs/CLIENT_CLARIFICATION_INTEGRATION_ARCHITECTURE.md` for full contract and security details.
