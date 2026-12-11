# Shared project context design

This is a design for a later phase. The current analysis route uses only the new `ClientInput` and does not send project history to Gemini.

## Source of truth

- `Message.content` keeps the exact client wording for each submitted request or clarification.
- `AnalysisRun.input_json` and `response_json` keep immutable per-run snapshots and evidence offsets.
- `BriefVersion` keeps each edit. The latest version is **not necessarily approved**; approval needs an explicit field or event before it can be used as an approved brief.
- `Project` and `Chat` identify scope. A future context builder can read across chats in one project.

## Minimal context builder

For a new analysis, load the latest approved brief (once approval exists), a compact set of current confirmed requirements with source message IDs and spans, open questions, and the most recent relevant client clarifications. Select by shared requirement topic, chat relevance, and recency, subject to a configurable token budget. Include original source excerpts for every carried fact. Keep all other history in the database and fetch it only if a specific issue requires it. Never use generated brief prose as evidence for a client fact.

The context builder should return a structured snapshot with source run IDs, message IDs, brief version ID, selected requirement IDs, unresolved question IDs, and a truncation indicator. Save that snapshot or its references with the new run so later audits can reconstruct what the model saw. If a referenced source is unavailable, omit its claim and mark the run degraded.

## Change tracking

Assign a stable canonical identity to each requirement across runs, separate from the per-response `r1` style ID. Match candidates by topic, meaning, and source lineage; a human review path is needed for ambiguous matches. For each new run, compare against the previous accepted snapshot and record `added`, `modified`, `removed`, and `unchanged` events. A removal means the client explicitly withdrew a requirement or a reviewer accepted that change; extractor silence alone is not removal. Store old/new statements, statuses, evidence references, run IDs, and timestamps. Keep the previous snapshot immutable so version history and scope changes remain explainable.

## Small schema changes needed later

Add an approval marker or event for `BriefVersion`, a project-scoped requirement identity and change-event table, and context-snapshot references on `AnalysisRun`. Do this in a new Alembic revision; do not change the existing migration. The context builder should be its own module and should not mutate stored analyses.
