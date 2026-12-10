# BriefReady - Official Problem Statement

> Transcribed from `BriefReady_Problem_Statement.docx.pdf` supplied by the team. This file captures the product requirements; the original PDF remains the authoritative source.

## Problem statement

Freelancers and small teams often receive project requests by chat or email. A request may leave out pages, features, content, deadlines, or the definition of done. Guessing those details can leave the client and builder expecting different results.

For example, "Build a modern website quickly" does not say how many pages are needed, what the site must do, who will provide the content, or what "quickly" means. Those details should be clarified before work begins, not silently invented by a tool.

Build **BriefReady**, a website where users paste a project request and receive a draft brief. It should separate confirmed requirements from unclear wording and missing decisions, quote the original request, and produce a deliverables checklist and questions for the client. Users must be able to edit and copy the result. No integrations are required.

## Expected outcome

Deliver a working website that turns one pasted request into an editable brief. It must show what is confirmed and what needs the client’s answer, without presenting assumptions as facts.

## Suggested product capabilities

- Accept one pasted project request as the core input and display its original wording beside the review.
- Extract explicitly stated deliverables, features, constraints, dates, and responsibilities.
- Label every point as **Confirmed**, **Unclear**, or **Missing**; cite the relevant phrase for confirmed and unclear items.
- Flag vague terms such as "modern", "simple", or "ASAP", and identify important decisions that remain unsettled.
- Generate an editable brief and checklist using only confirmed details; mark unresolved fields as **To be confirmed**.
- Suggest a short, prioritised list of questions that the user can copy and send to the client.

## Submission expectations relevant to implementation

- **Round 1:** demonstrate the problem, users, evidence, end-to-end workflow, planned features and stack, responsible design, role allocation, and expected impact.
- **Round 2:** provide a functional MVP, accessible source repository, working demonstration, architecture and technical decisions, disclosed dependencies/AI services, testing or feedback evidence, and each member’s contribution.
- **Round 3:** provide the final product, documentation/presentation, reliability evidence, privacy/security/accessibility discussion, limitations, roadmap, and contribution details.

## Integrity constraints

Work must be completed in the event’s allowed build window. Reused material, external services, and significant AI assistance must be disclosed. The team should retain commit history and clear records of individual contributions.
