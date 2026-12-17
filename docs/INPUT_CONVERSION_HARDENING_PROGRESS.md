# Input Conversion Hardening Progress

This document records the six hardening phases and their verification status.

## Phase 1 — Markdown fidelity and source evidence

- Normalization now converts CRLF and standalone CR to LF without stripping
  indentation from Markdown content or code blocks.
- Runs of framing/excess blank lines are handled outside fenced code while
  fenced and indented code content remains intact.
- Source segments are validated against their final Markdown slices. Invalid
  offsets are rejected instead of being clamped.
- Offsets are Python Unicode code-point offsets, inclusive at the start and
  exclusive at the end. JavaScript clients must account for UTF-16 indexing.
- Verification: `python -m compileall -q backend/app/converters backend/tests`.
- Pytest verification is pending because the current environment does not have
  the `pytest` package installed.

## Phase 2

Pending.

## Phase 3

Pending.

## Phase 4

Pending.

## Phase 5

Pending.

## Phase 6

Pending.
