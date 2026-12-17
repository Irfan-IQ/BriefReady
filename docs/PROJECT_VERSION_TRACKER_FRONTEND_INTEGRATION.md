# Future Frontend Integration

The current backend supports only private project version creation, history, latest retrieval, and individual snapshot retrieval. It provides no semantic comparison or fabricated comparison result.

Future UI work can:

- retrieve and display version numbers, titles, and timestamps;
- retrieve individual opaque snapshots;
- let a developer select two versions;
- request a future comparison endpoint; and
- render common, added, removed, changed, and contradictory requirements only when the future comparison engine supplies them.

The frontend must treat snapshot text as untrusted content, respect schema/format versions, avoid assuming every snapshot is an Option B ledger, and keep project access private through the existing authenticated API.
