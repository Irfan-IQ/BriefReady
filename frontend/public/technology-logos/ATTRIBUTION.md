# Technology logo attribution

All logos in this directory are shipped locally so that BriefReady does not
depend on external image hosts at runtime.

## Sources

- **Devicon** — https://github.com/devicons/devicon — MIT license.
  Used for the colored official-brand SVGs (React, Next.js, Vue, FastAPI,
  Node.js, PostgreSQL, Django, and others).

- **Simple Icons** — https://github.com/simple-icons/simple-icons — CC0 1.0
  Universal. Used for monochrome brand marks where Devicon lacks a
  corresponding asset (Supabase, Vercel, Fly.io, AWS ECS, Amazon S3, Google
  Gemini, Clerk, Render, Railway, GitHub Actions, OpenAI, Anthropic, Hugging
  Face, LangChain, Celery, Stripe, SQLAlchemy, Rust, Auth0, AWS, SvelteKit).

## Trademark note

Every logo in this directory is the trademark of its respective owner and is
used solely to identify the technology it represents inside BriefReady's
recommendation UI. No endorsement is implied.

Downloaded via:

- `https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/<name>/<name>-original.svg`
- `https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/<slug>.svg`

If a logo asset needs to be refreshed, re-download from the same URL and keep
the local filename stable so `frontend/src/lib/technologyLogos.ts` continues to
resolve it.
