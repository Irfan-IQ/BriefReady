# BriefReady — Solution

A tool for freelancers and small teams. Paste the client's request. Get back a reading of what's actually settled, what's shaky, and what to ask the client before writing a line of code.

---

## 1. Core idea

The user drops in the client's message. The tool does three things:

1. Pulls out the features, deliverables, dates, and responsibilities the client actually stated.
2. Scores how confident we are that each item is settled, not guessed.
3. Produces a plan to proceed, plus a short list of questions to send back.

No assumption is dressed up as a fact.

---

## 2. Extraction pipeline

We don't trust one model on its own. The same prompt runs through three parallel paths:

- **LLM pass** — reads the request end to end, pulls out features, constraints, and intent.
- **NLP pass** — entity extraction, dependency parsing, verb-object pairs for tasks.
- **Regex pass** — numbers, dates, durations, counts. Deterministic, cheap, right.

Then a **comparison engine** lines the three up.

- If the three agree on an item → mark it **Confirmed**, keep moving.
- If they disagree → push the original prompt, the NLP output, the LLM output, and the comparison report back to a second LLM call for a reconciled answer.

The NLP output is the fallback when a tie-break is needed, because it's grounded in the actual sentence structure rather than generated.

---

## 3. Input handling

The client could send anything. We normalise everything to markdown before the pipeline runs.

| Input | Converter |
|---|---|
| PDF | Open-source PDF parser → markdown |
| HTML | Open-source HTML-to-md |
| Plain text | Python `unstructured` library → our own structuring pass → markdown |
| Audio (voice note, call recording) | Whisper (open-source) → text → markdown |
| Live voice | In-browser speech-to-text, same as ChatGPT / Claude's voice input |

Everything downstream reads markdown. One format, one pipeline.

---

## 4. Projects

Like Claude's Projects. Each project holds:

- Shared context the user uploads once (past briefs, style notes, client preferences).
- Multiple chats inside the project, all sharing that context.
- Version history of the brief as it evolves.

This is where the freelancer actually lives day to day, not in one-off chats.

---

## 5. Suggested technical stack

For software projects, the tool recommends a stack.

- A **rule-based tag matcher** maps extracted features to candidate stacks (hardcoded, deterministic).
- An **AI pass** suggests stacks based on the broader request.
- Both candidate lists are merged and scored against weighted criteria: fast deployment, scalability, fast technical execution (more can be added).
- Ranking uses **MCDA (Multi-Criteria Decision Analysis)**.

In the UI, the user picks what they care about most (fast delivery vs scalability vs something else). The ranking re-sorts live, and they get the stack that fits their actual constraint.

---

## 6. Action brief

Once we know the deliverables, we need to tell the user what to do next.

- Pull candidate tasks from both the NLP pass and the LLM pass.
- Map dependencies between tasks (task B needs task A finished first).
- Build a **DAG**.
- Run **Kahn's algorithm** for topological sort.
- Present tasks in dependency order, with priority surfaced.

The user sees a clean sequence: do this first, then this, then this. No guessing which thread to pick up.

---

## 7. Gmail connector

Most freelancer briefs land in email. The tool connects to Gmail via the **Gemini API**:

- Read incoming client mail.
- Feed it straight into the extraction pipeline.
- Draft replies (the clarifying-questions mail) inside the tool.
- Send from the user's own account.

The freelancer never has to copy-paste between tabs.

---

## 8. Change tracking

Clients change their minds. Mid-project, mid-call, mid-feature.

The tool keeps every version of the brief and surfaces a **comparison view**:

- A table of what changed between versions (added, removed, modified).
- A timeline graph showing when each change came in.

The freelancer can point at it when scope creeps, and the client can see their own trail.

---

## Flow summary

```
Client request (email / pdf / audio / text / voice)
        ↓
     Converter → markdown
        ↓
LLM + NLP + Regex (parallel)
        ↓
   Comparison engine
        ↓
   Confirmed / Unclear / Missing
        ↓
   ┌────────────┬───────────────┬──────────────┐
   ↓            ↓               ↓              ↓
Brief doc   Stack ranker    Action DAG    Questions for client
            (MCDA)          (Kahn's)
```

---

## What we're not doing

- No integrations beyond Gmail for round 1.
- No autonomous replies to the client. Drafts only, the user sends.
- No stack recommendation unless the request is actually a software project.
- No assumption written into the brief without a quoted phrase to back it.
