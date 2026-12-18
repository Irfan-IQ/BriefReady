# Future Option B Integration

## Current integration

`capture_if_meaningful(db, project, user_id, trigger=..., operation_id=...)` is now called inside the successful project analysis, owner review, and clarification application transactions. The caller locks the project row and commits once; capture flushes but never commits. It compares a semantic fingerprint against the latest trusted canonical snapshot, ignoring evidence repetitions and confidence fluctuations while preserving statement, category, status, lifecycle, modality, polarity, verification state, and relationships. It skips empty and unchanged states. A pre-mutation baseline records an existing populated ledger at capture time when no canonical history exists. The clarification application uses its durable application ID as operation identity; replay returns before capture.

The comparison path validates canonical format, schema, project association, provenance, and content digest. It matches stable IDs, explicit supersession, exact content, then bounded local embedding/NLI candidates. It classifies changes, reports evidence-backed potential conflicts, and builds graph data. It does not alter project state.

## Original proposed integration (historical)

The intended future boundary is:

```text
Option B canonical project requirement ledger
                    |
                    v
Future project snapshot adapter
                    |
                    v
Generic version creation service
                    |
                    v
Immutable project version storage
```

Option B must determine canonical requirement representation, stable identities, semantic equivalence, evidence, supersession, omission versus removal, contradiction semantics, full-project snapshot generation, automatic capture timing, and comparison graph contracts. None of those decisions are implemented here.

Future comparison will consume two stored snapshots through an adapter:

```text
Project Version A       Project Version B
         |                       |
         +-----------+-----------+
                     |
                     v
         Future semantic comparison
                     |
                     v
    Common / Added / Removed / Changed
             Potential contradictions
                     |
                     v
            Comparison graph output
```

The storage layer permits multiple `snapshot_format` and `schema_version` values to coexist, but opaque JSON is not automatically semantically compatible. An adapter must understand or explicitly migrate formats before comparison. Adapters must construct an explicit full-project snapshot and call `create_project_version()`; the application does not capture analysis runs automatically.
