# Frontend implementation phases

This plan uses the existing React frontend, the backend contracts in `FRONTEND_HANDOVER.md`, and the BriefReady lavender and purple presentation palette. Each phase ends at a review and commit point.

1. **Workspace foundation — complete.** Branded responsive shell, project and conversation navigation, request intake, saved run selection, and loading, empty, success, and error states. Mock mode uses the current full-pipeline fixture.
2. **Evidence and brief review — complete.** Requirement review highlights validated source spans, separates confirmed/unclear/missing findings, groups analysis warnings, and provides a preview, editor, and immutable brief version history.
3. **Clarification prioritisation — complete.** Show saved questions in TOPSIS order with relative scores and reasons, offer three ranking focuses, support question selection, and create a copy-ready client message.
4. **Delivery intelligence — complete.** Show action-plan dependencies, stages, and blockers; compare software stack candidates and rerank them. Non-software requests do not show stack recommendations.
5. **Shared context and Gmail — complete.** Project context editor and project knowledge summary, optional Gmail connect/search/detail/thread selection/import, reply preview and explicit draft create/update. Responsive layouts and accessible labels, status messages, and keyboard focus styles cover these panels.

The current frontend does not send email. Gmail remains an optional connector, and draft creation requires a user action.
