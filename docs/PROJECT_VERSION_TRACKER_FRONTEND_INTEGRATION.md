# Project Version Tracker frontend

The project tracker lives at `/app/p/:projectId/versions`, linked from each project overview. It uses the authenticated project version endpoints documented in `PROJECT_VERSION_TRACKER_API.md`.

## Data flow

- History requests use metadata pagination (`limit=20`, `before_version`) and do not download snapshots to populate the timeline or count summaries.
- Snapshot details are fetched only after the user opens a version. The viewer renders requirements only for `project_requirement_ledger` schema 1; all other formats receive an explicit unsupported-format state.
- Comparisons post the selected directional version IDs to `/versions/compare` with `include_graph=true`. The page renders backend change classifications, graph nodes and edges, conflict evidence, summary counts, semantic status, comparison status, and warnings. It does not infer semantic matches or contradictions in the browser.
- Comparison IDs and the active view are kept in query parameters. Effects ignore stale history and comparison responses when the project or selected versions change.
- Mock mode returns four deterministic project version fixtures. Guest preview mode has no version history and never borrows mock project data.

## UI behavior

The timeline supports metadata pagination and read-only snapshots. The compare view supports directional selectors, swap, self-comparison prevention, changes/contradictions/all graph filters, node and connector selection, zoom, a relationship list, contradiction evidence, and expandable classified change details. The graph is horizontally scrollable on small screens and includes an accessible list alternative. Reduced-motion preferences disable decorative transitions.

## Verification

From `frontend/` run:

```text
npm run typecheck
npm run lint
npm run build
npm run test:mock
```

`test:mock` also checks version pagination, snapshot retrieval, revision and clarification classifications, contradiction fixture data, comparison direction, and self-comparison rejection.

The backend remains responsible for project ownership, canonical snapshot validation, semantic matching, contradiction classification, and comparison limits. Manual snapshots can be opened but are not necessarily comparable; the UI displays the backend error when the comparison endpoint rejects them.
