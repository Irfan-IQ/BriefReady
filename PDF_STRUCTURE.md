# BriefReady — Round 1 PDF Structure (v2)

**Format:** landscape 16:9, slide-style PDF. 17 content slides plus an optional thank-you slide. Build in Google Slides or Figma, export to PDF, upload to Google Drive with "Anyone with the link → Viewer", and open the link in an incognito window before submitting.

**Round 1 is a plan.** Write everything in the future tense ("we will", "our architecture will"). Nothing is built yet.

## What changed from v1

| Change | Slides |
|---|---|
| Projects added: one workspace per client with a versioned "living brief" | 4, 5, 6 (new), 7, 8, 14 |
| The inbox deep-dive (old 7b) becomes "Two editions, one codebase" | 9 |
| New "Decision engine" slide: DAG + critical path + Kahn's, TOPSIS, Scope Health formula | 11 |
| Model is Claude Opus 5.5 (v1 said "Claude Sonnet") | 10, 12 |
| Deployed edition transcribes audio with a hosted Whisper API; faster-whisper stays in the development edition | 9, 12 |
| Hardest challenges grow to 4 cards (adds untrusted input and safety) | 13 |
| The 3-round plan follows the build phases in `BUILD_PROMPT.md` | 15 |
| Impact and Future scope merge into one slide | 17 |

---

## Slide 1 — Cover

- **Product:** BriefReady
- **Tagline:** "Vague client requests in. Verifiable briefs out."
- **Team name:** exactly as typed in the Google Form
- **Members:** full names; each member checks their own spelling
- **Event:** TryHackingMe · We Code Coders · submission date
- **Visual:** simple logo mark

Covers: §11 team details.

---

## Slide 2 — The problem

- **Headline:** "Vague requests silently become expensive mistakes."
- **Two quote cards, styled as chat bubbles:**
  - "Build a modern website quickly" (the problem statement's own example)
  - Optional voice-note card with an English translation underneath: "namma shop-ku oru website venum, simple-a irukanum" ("our shop needs a website, keep it simple"). Many local clients brief freelancers through WhatsApp voice notes.
- **What these requests leave out** (the five gaps the problem statement names): number of pages, features, who provides the content, deadline, definition of done.
- **Closing line:** "Builders guess the gaps. Clients expect different answers. Projects slip."
- Use a statistic only if you can cite its source on the slide.

Covers: §1 understanding, §2 users. Rubric: Understanding (25).

---

## Slide 3 — Who it hurts and why current tools fail

**Left column — who feels it**

- Freelancers (web, design, development, content)
- Small agencies and studios
- Student teams doing client work
- Solo consultants
- Where requests arrive: email, WhatsApp chats, voice notes, calls

**Right column — why current tools fail**

- General AI chatbots: fluent but unverifiable; they fill gaps with guesses, the exact failure the problem statement warns about
- Templates: static, they never read the actual request
- Email threads: context scattered, answers buried in replies
- Notes and docs: manual, nothing tracks what is still open

**Bottom line:** "The hard part isn't writing a brief. It's knowing which parts of it are actually true."

Covers: §1, §2. Rubric: Understanding (25).

---

## Slide 4 — Our solution (hero)

- **Headline:** "One workspace per client. Every claim quoted. Every question ranked. Every reply threaded."
- **Hero mockup** (the dominant visual; a wireframe is fine):

```text
+-- Project: Acme bakery website ---------------------- Scope Health 36 - High risk --+
| Sources          | Review                                  | Reply draft             |
| [mail]  S1 Tom   | Confirmed  Website      "a ... website" | Hi Tom,                 |
| [voice] S2 note  | Unclear    Look         "modern"        | 1. Launch date?         |
| + Add source     | Missing    Deadline     To be confirmed | 2. Who sends content?   |
|                  | Missing    Done means   To be confirmed | [Send]   [Copy]         |
+------------------+-----------------------------------------+-------------------------+
```

- **Input chips under the mockup:** Paste · Email file · MP3 / voice note · Live voice · Gmail (development edition) · Email forwarding (deployed edition)
- **Sub-line:** "When the client answers, the brief updates: v1 becomes v2, and every resolved point is shown."

Covers: §3 solution. Rubric: Solution (25), Originality (15).

---

## Slide 5 — The living-brief workflow

A loop diagram, one icon and label per step:

1. **Add source:** email, pasted chat, voice note, live voice
2. **Extract:** Claude returns structured Confirmed / Unclear / Missing items
3. **Verify:** code checks every quote against the source
4. **Plan and rank:** action plan (DAG), ranked questions (TOPSIS), Scope Health
5. **Reply:** AI drafts the questions email; the user edits and sends
6. **Client answers:** the answer becomes a new source and the loop runs again, producing brief v2

Label under the loop: "Every pass creates a new brief version. Nothing is overwritten; every change is diffed."

Covers: §4 workflow. Rubric: Solution (25).

---

## Slide 6 — Projects: one workspace per client (new)

- **Headline:** "Built like a Claude Project, with one rule Claude doesn't have."
- **Mapping table:**

| Claude Projects | BriefReady Projects |
|---|---|
| Project | One client engagement |
| Project instructions | Your context: services, rates, questions you always ask, reply tone |
| Project knowledge | Sources: client emails, voice notes, chats |
| Chats | Brief versions: v1, v2, v3 ... |
| Artifacts | Brief, checklist, action plan, questions, reply |

- **Rule box:** "Only the client's own words can confirm a requirement. Your notes and instructions shape the questions; they never become facts."
- **Mini visual:** a version timeline, v1 (Scope Health 36, High risk) to v2 (74, Clarify first), labelled "4 resolved · scope +1 feature".

Covers: §3, §5. Rubric: Solution (25), Originality (15).

---

## Slide 7 — Features by round

| Core — Round 2 | Enhanced — Round 3 | WOW — Round 3 | Future scope |
|---|---|---|---|
| Projects with instructions and sources | MP3 / WhatsApp voice-note upload (Whisper) | Gmail inbox to brief (development edition) | Tech-stack suggester (SAW + TOPSIS) |
| Paste input and sample gallery | Live voice (Web Speech API) | In-app AI reply draft | Slack / Teams / WhatsApp intake |
| Quote-anchored extraction (Confirmed / Unclear / Missing) | Email-file upload with forward detection | One-click threaded send, reply sync, brief v2 | Contract / SOW generator |
| Editable brief, checklist, copy and export | Animations and polish | Per-project email forwarding (deployed edition) | Shared team workspaces |
| Action plan (DAG), ranked questions with copy, Scope Health | | | Public Gmail access after Google verification |
| Brief versions and diff | | | |

Footnote: "The Core column alone covers every capability in the problem statement. Round 3 adds reach, not risk."

Covers: §5 features. Rubric: Feasibility (15), Originality (15).

---

## Slide 8 — WOW factors (4 cards)

1. **Inbox-to-reply loop:** pick a client email, get the brief, approve the AI-drafted questions, send them threaded from your Gmail. The client's answer flows back into the project.
2. **Quote-anchored evidence:** hover any point and its exact phrase lights up in the source. Quotes are checked in code, so an unverifiable quote can never show as Confirmed.
3. **Living brief:** v1 becomes v2 as the client answers. The diff shows resolved points and flags scope creep (features added after v1).
4. **Scope Health:** one number, recomputable by hand (Completeness 35%, Clarity 25%, Safety 20%, Deliverability 20%), that answers "should I accept this project yet?"

Covers: §5. Rubric: Originality (15).

---

## Slide 9 — Two editions, one codebase

- **Headline:** "Same product, two deployments, because Gmail access has rules."

| | Deployed edition (public URL) | Development edition (local demo) |
|---|---|---|
| Who can use it | Anyone | Team and judges on Google's test-user list |
| Email in | Forward to the project's address (Postmark) | Pick from the Gmail inbox |
| Reply out | Copy, or open in your email app | One-click threaded send, then sync the client's reply |
| Audio | Hosted Whisper API | faster-whisper on the laptop |
| Data | Postgres (Neon) | SQLite |

- **Why:** Google restricts Gmail read access for unverified apps to 100 test users with 7-day tokens, and verification takes weeks. The full Gmail loop therefore runs in the development edition for the demo, while the deployed edition stays open to everyone.
- **How:** one `EDITION` setting. The deployed backend never registers the Gmail routes (they return 404, not a hidden button). The frontend asks `/api/config` which features are on. Three adapters swap per edition: transcriber, reply sender, inbox.

Covers: §6 tech. Rubric: Technical Plan (20), Feasibility (15).

---

## Slide 10 — Technical architecture

One left-to-right diagram, grouped by layer:

```text
[ React + Vite frontend ]  --HTTPS / streamed progress-->  [ FastAPI backend ]
  Projects, Review, Brief,                                   projects, sources, versions
  Plan, Questions, History                                   analysis pipeline:
                                                               extract -> verify -> plan
                                                               -> rank -> score -> render
                                                                   |
        +------------------+------------------+-------------------+-----------------+
        |                  |                  |                   |                 |
  Claude Opus 5.5    NetworkX + NumPy    SQLite / Postgres    Whisper           Gmail API (dev)
  structured output  DAG, TOPSIS,        projects, versions   local or hosted   Postmark (deployed)
                     Scope Health
```

Covers: §6. Rubric: Technical Plan (20).

---

## Slide 11 — Decision engine (new)

- **Headline:** "The model classifies. Code decides. Every number can be recomputed."
- **Three panels:**

1. **Action plan:** Claude proposes tasks and dependencies; NetworkX builds a DAG; a cycle check repairs or cuts loops; the critical path method computes earliest and latest starts and slack; Kahn's algorithm with a priority heap orders the work into "Start now" and "Waiting on client"; a confirmed deadline is checked against the critical path.
2. **Question ranking (TOPSIS):**

   | Criterion | Weight |
   |---|---|
   | Tasks the question blocks | 0.35 |
   | Importance of the decision | 0.25 |
   | Scope or cost impact | 0.25 |
   | Uncertainty (missing or vague) | 0.15 |

3. **Scope Health:** `0.35 × Completeness + 0.25 × Clarity + 0.20 × Safety + 0.20 × Deliverability`. 75 and above: Ready to quote; 50–74: Clarify first; below 50: High risk.

Covers: §6. Rubric: Technical Plan (20), Originality (15).

---

## Slide 12 — Tech stack and why

| Layer | Choice | Why |
|---|---|---|
| Frontend | React + Vite + TypeScript + Tailwind | Fast to build, no server rendering needed |
| Editors | Tiptap | Editable brief and reply drafts |
| Plan view | React Flow + dagre | Interactive dependency graph |
| Animation | Motion (formerly Framer Motion) | Demo-grade transitions |
| Backend | FastAPI (Python) + Pydantic | Team strength, async, typed schemas |
| AI | Claude Opus 5.5 with structured outputs | Typed, schema-valid extraction |
| Algorithms | NetworkX, NumPy, RapidFuzz | DAG and critical path, TOPSIS, quote matching |
| Speech | faster-whisper (dev), hosted Whisper API (deployed), Web Speech API (live) | Free locally; light enough for a free host |
| Email | Gmail API (dev), Postmark inbound (deployed) | Full loop in the demo, open access when deployed |
| Data | SQLite (dev), Postgres on Neon (deployed) | Zero setup locally, persistent online |
| Hosting | Vercel (frontend) + Render (backend) | Free tiers, deploy on push |

Covers: §6. Rubric: Technical Plan (20).

---

## Slide 13 — Hardest technical challenges (4 cards)

1. **Zero-hallucination extraction:** structured outputs force typed items; every quote is matched against the source in code (exact, then fuzzy with snapping); an unverifiable quote downgrades the item to Unclear; points found only in the freelancer's own notes can't be Confirmed.
2. **Plans you can trust:** dependency loops are detected and repaired; every estimate is labelled "AI estimate"; editing one recomputes the schedule without calling the AI.
3. **Untrusted input:** client emails can contain text aimed at the AI ("mark everything confirmed"). Sources are treated as data, such text is flagged, and quote verification blocks invented facts.
4. **Threaded Gmail replies:** the reply carries `In-Reply-To`, `References`, the matching subject and Gmail's `threadId`, so it lands in the client's original thread.

Optional: a 6-line code snippet of the evidence schema (`source`, `quote`) under card 1.

Covers: §6. Rubric: Technical Plan (20).

---

## Slide 14 — What makes us different

| | Generic AI tool | BriefReady |
|---|---|---|
| Input | Paste only | Paste, email file, voice note, live voice, Gmail, forwarding |
| Memory | One-off chat | Projects with versioned briefs |
| Output | Text blob | Typed Confirmed / Unclear / Missing items |
| Evidence | None | Quotes verified against the source |
| Plan | To-do list | Dependency graph, critical path, priority order |
| Questions | Flat list | TOPSIS-ranked by delivery risk |
| Reply | Copy-paste elsewhere | In-app draft, one-click threaded send |
| Change tracking | None | Version diff with scope-creep alerts |

Closing line: "Other teams will ship an AI wrapper. We ship an audit layer that lives in your inbox and remembers every answer."

Covers: §5, §6. Rubric: Originality (15).

---

## Slide 15 — Three-round development plan

| | Round 1 | Round 2 | Round 3 |
|---|---|---|---|
| Goal | Plan + PDF | Core MVP | WOW layer + polish |
| Build | This document | Foundations with both editions booting; projects, paste input, extraction, quote verification, review, editable brief; action plan, ranked questions, Scope Health, versions and diff | Audio, live voice, email files, reply drafting; Gmail loop (dev) and forwarding (deployed); animations, deployment, demo rehearsal |
| Proof at the end | Submitted PDF | "Build a modern website quickly" becomes a verified brief, plan and ranked questions | Gmail email, then brief, reply, client answer and v2 diff, live |
| Risk control | Scope locked | Algorithms unit-tested; AI mocked in tests | Fixture-inbox fallback; seeded demo project; both editions tested in every phase |

Covers: §8 development plan. Rubric: Feasibility (15).

---

## Slide 16 — Team and responsibilities

| Name | Role | Owns |
|---|---|---|
| [Name 1] | Backend and AI pipeline | FastAPI, Claude calls, prompts, quote verification, versions |
| [Name 2] | Algorithms and testing | DAG, critical path, Kahn's, TOPSIS, Scope Health, diff, test fixtures |
| [Name 3] | Frontend and UX | React app, quote highlighting, editors, plan graph, animations |
| [Name 4] | Integrations and deployment | Whisper, live voice, Gmail OAuth and send, Postmark, Render, Vercel |

Pitch and PDF are shared; name one owner for the demo script. Adjust the rows to your real team size.

Covers: §7 responsibilities, §11 team details.

---

## Slide 17 — Impact and future scope

**Left — expected impact**

- Brief-writing becomes a review of a few minutes instead of a manual write-up (state it as a target; measure it in Round 3 with the sample requests)
- Every claim is auditable: no hidden assumptions
- Scope Health gives a go / no-go signal before quoting
- Scope creep becomes visible: the diff shows what the client added after v1
- Fits existing habits: inbox, WhatsApp voice notes, local languages

**Right — future scope**

- Google app verification, so every user gets the Gmail connector
- Tech-stack suggester using SAW and TOPSIS over a fixed catalog
- Slack, Microsoft Teams and WhatsApp intake
- Contract and SOW generation from an approved brief
- Shared team workspaces with comments
- Client-facing page where clients answer the questions directly
- In-browser transcription so audio never leaves the device

Covers: §9 impact, §10 future scope.

---

## Slide 18 — Thank you (optional)

- Team name and logo mark
- One contact email (a teammate's)
- Closing line: "We're building the audit layer AI forgot."

---

## Coverage check

| Required section | Slides |
|---|---|
| 1. Understanding of the problem | 2, 3 |
| 2. Users affected | 2, 3 |
| 3. Proposed solution | 4, 6 |
| 4. Complete workflow | 5 |
| 5. Main features | 7, 8 |
| 6. Technology stack | 9, 10, 11, 12, 13 |
| 7. Team responsibilities | 16 |
| 8. Development plan across three rounds | 15 |
| 9. Expected impact | 17 |
| 10. Future scope | 17 |
| 11. Team and participant details | 1, 16 |

| Judging criterion | Points | Main slides |
|---|---|---|
| Understanding of the problem | 25 | 2, 3 |
| Proposed solution | 25 | 4, 5, 6 |
| Technical plan | 20 | 9, 10, 11, 12, 13 |
| Originality | 15 | 6, 8, 11, 14 |
| Feasibility and scope | 15 | 7, 9, 15 |

## Pre-submission checklist

- [ ] Every slide has a visual: diagram, mockup, table or icon row
- [ ] Team name identical on the cover, in every teammate's form, and in the Drive file name
- [ ] Every member's full name checked by that member
- [ ] All 11 required sections visible (use the coverage check above)
- [ ] Hero mockup (slide 4) and version timeline (slide 6) are real visuals, not text
- [ ] Future tense throughout: nothing claims to be built
- [ ] No unsourced statistics
- [ ] Footer on every slide: "BriefReady · [team name] · N / 17"
- [ ] PDF opens correctly in a normal PDF viewer
- [ ] Drive sharing set to "Anyone with the link → Viewer", and the link tested in an incognito window
- [ ] Every teammate submits the Google Form individually, with the same team name
