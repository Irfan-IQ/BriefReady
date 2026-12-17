# Future Option B Integration Boundary

The future flow is:

```text
Question generator -> pipeline adapter -> generic question definitions -> clarification form service
Persisted answers -> human review -> future answer-to-evidence adapter -> Option B pipeline
```

The adapter supplies `question_text`, one of the explicit question types, options, validation configuration, ordering, and optional schema-versioned `source_metadata`. The form service owns persistence, validation, publication, sharing, submission, and review. It does not import the analysis engine, require an `AnalysisRun`, create canonical requirement IDs, infer types, call Gemini, update `Project.shared_context`, or trigger analysis.

The future answer adapter is responsible for interpreting reviewed answers, associating them with future requirement identities, updating evidence, and requesting reanalysis/semantic verification. No current analysis contract is assumed by this subsystem.

The current clarification-form implementation does not generate questions or interpret answers. Its persisted answers remain generic JSON and its submission policy/idempotency rules are independent of the analysis and conversion contracts.
