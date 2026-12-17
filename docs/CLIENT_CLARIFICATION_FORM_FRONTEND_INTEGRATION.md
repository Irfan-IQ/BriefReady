# Frontend Integration Notes

The future developer builder should create a draft, edit metadata, render the seven `question_type` variants, configure stable option IDs and validation limits, reorder questions, preview, publish, and copy the one-time share token/link. It should not render untrusted text as HTML.

The public client view should fetch the token URL, select an input component from `question_type`, preserve stable option IDs, display server validation errors, submit an idempotency key, and handle 404 as expired, closed, or revoked. It should show only the acknowledgement returned by the public submission endpoint.

The developer response view should use the private submission endpoints, pair answers with the stored question order, display timestamps, mark a response reviewed, and edit private notes. Review fields must never be sent to the public client.

Public fetch and submit responses are `no-store`; public tokens are bearer credentials. A trusted `share_url` is optional and is returned only when `CLARIFICATION_FRONTEND_URL` is configured. Reuse of an idempotency key with changed content is a conflict.
