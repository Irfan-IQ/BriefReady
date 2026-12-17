# Future Option B Integration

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
