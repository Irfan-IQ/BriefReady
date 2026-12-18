# Phase 4 deployment profiles

The backend image has one ASGI worker to avoid duplicating local model memory. It runs Alembic migrations before serving and checks `/api/v1/ready`. Supply `DATABASE_URL` and `GEMINI_API_KEY` as deployment secrets; never bake them into the image.

## Lightweight profile

Build from `backend/` with `docker build -t briefready-api .`. Run with `SEMANTIC_MODE=off`, one worker, and a PostgreSQL `DATABASE_URL`. The response marks semantic verification as unavailable or limited. This profile has not been measured on the deployment host.

## Local semantic profile

Build with `docker build --build-arg SEMANTIC_ASSETS=1 -t briefready-api-semantic .`. The build installs ONNX Runtime and Tokenizers and downloads quantized embedding and NLI files from the pinned model revisions in `scripts/provision_semantic_models.py`, checking the model files' SHA-256 hashes. Run with `SEMANTIC_MODE=required`. The current ONNX assets require an AVX2-capable x86 CPU. `SEMANTIC_MODE=auto` reports degraded verification if assets cannot load.

The build needs network access for Python dependencies, the spaCy English package, and, in semantic mode, model assets. Runtime inference performs no downloads. The image was not built in this Windows development session; Docker availability, memory fit, and host CPU support still need deployment validation. The current requirements use compatible version ranges, while model revisions are fixed. Produce a fully locked dependency set before a strict reproducible production release.

## Operational checks

- `/api/v1/health` checks process liveness.
- `/api/v1/ready` checks provider configuration and database connectivity. When semantic mode is `required`, it also checks that model assets exist. It does not run a model inference or measure memory.
- Capture `pipeline_run` JSON log lines and run `python scripts/summarize_phase4_telemetry.py <log-file>` for stage medians/P95, status mix, and cache hit rate.
- Keep `ANALYSIS_DEADLINE_SECONDS`, extraction/reconciliation budgets, semantic concurrency limits, and one worker sized to measured deployment latency and memory. Do not infer deployment readiness from local mock tests.
