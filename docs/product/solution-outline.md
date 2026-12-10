# Team Solution Outline

> This is the team's planned solution, distinct from the official minimum problem statement.

## Product direction

BriefReady should accept client requests from text, documents, audio, live voice, and eventually Gmail; normalise each input to Markdown; then produce an evidence-backed brief, clarifying questions, task sequence, and (for software projects) stack recommendations.

## Planned processing flow

```text
Client request (email / PDF / audio / text / voice)
  -> normalise to Markdown
  -> LLM + NLP + regex extraction
  -> comparison / reconciliation
  -> Confirmed / Unclear / Missing
  -> brief, questions, action DAG, and optional stack ranking
```

## Planned extensions

- Project workspaces with shared uploads, multiple chats, and version history.
- Change comparison showing added, removed, and modified requirements over time.
- Voice transcription and document-to-Markdown conversion.
- Rule-based and AI-assisted technology-stack ranking using weighted MCDA criteria.
- Dependency-aware action briefs using a DAG and topological ordering.
- Gmail import and reply drafts only; never autonomous client replies.

## Non-negotiable product rule

Every stated requirement must remain traceable to the client’s original wording. Assumptions must not be written into the brief as facts.
