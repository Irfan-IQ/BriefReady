# Frontend implementation phases

This plan uses the existing React frontend, the backend contracts in `FRONTEND_HANDOVER.md`, and the BriefReady lavender and purple presentation palette. Each phase ends at a review and commit point.

1. **Workspace foundation — complete.** Branded responsive shell, project and conversation navigation, request intake, saved run selection, and loading, empty, success, and error states. Mock mode uses the current full-pipeline fixture.
2. **Evidence and brief review.** Redesign requirement review with source evidence, clear confirmed/unclear/missing distinctions, analysis warnings, and a polished versioned brief editor.
3. **Clarification prioritisation.** Show questions in priority order with TOPSIS scores and reasons, allow selection and reranking, and create a copy-ready client message.
4. **Delivery intelligence.** Add action-plan dependencies and blocked tasks, plus software stack comparison and reranking. Keep non-software empty states intentional.
5. **Shared context and Gmail.** Add project knowledge/context, optional Gmail connect and selected import, reply preview and draft creation, then complete responsive and accessibility review.

The current frontend does not send email. Gmail remains an optional connector, and draft creation requires a user action.
