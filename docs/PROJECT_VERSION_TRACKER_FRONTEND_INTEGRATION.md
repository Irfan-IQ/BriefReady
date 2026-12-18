# Version Tracker frontend handover

The backend now exposes authenticated project history and canonical comparison. No frontend files were changed.

1. `GET /api/v1/projects/{project_id}/versions?limit=20&before_version=N` returns descending metadata and `next_before_version`. Show `version_number`, title, and `created_at` chronologically.
2. `GET /api/v1/projects/{project_id}/versions/{version_id}` returns the stored snapshot and its evidence. Manual snapshots may have arbitrary formats.
3. `POST /api/v1/projects/{project_id}/versions/compare` accepts `base_version_id`, `target_version_id`, and `include_graph`. Both versions must be trusted `project_requirement_ledger` schema 1 snapshots from this project.
4. Show `changes` using `change_type`, `flags`, `base`, `target`, `match_method`, and `explanation`. Primary categories include common, added, removed, modified, clarified, superseded, rejected, and uncertain. Summary change categories are exclusive; flags describe additional dimensions.
5. Show `conflicts` separately. Only `classification=unresolved` counts as an open conflict. `intentional_revision`, `resolved`, and `uncertain` are distinct.
6. If requested, `graph.nodes` and `graph.edges` contain stable IDs and machine-readable relationships. Added/removed records have one node. Use each node's `version_id` and `stable_requirement_id` to open evidence details.
7. Show `semantic_status`, `comparison_status`, and `warnings`. Exact matching works when local models are unavailable; unmatched records can remain limited or uncertain.

For an existing project with a populated ledger and no canonical history, the owner may call `POST /api/v1/projects/{project_id}/versions/canonical-checkpoint` to record its current state. The returned timestamp is the capture time, not a reconstructed historical date.

Evidence quotes and source references stay in immutable snapshots. A source chat or analysis may later be deleted, so the UI should check navigation availability before linking to it. Treat all stored text as untrusted content. Authentication and project ownership remain required on every endpoint.
