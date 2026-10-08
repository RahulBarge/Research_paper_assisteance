# Operations and production preparation

## Local stack

Use `docker compose -f infrastructure/docker-compose.yml up --build`. Backend startup runs Alembic migrations and then starts Uvicorn. Compose waits for PostgreSQL and Redis health checks plus Qdrant process startup before starting the API; the UI waits for API liveness. The API readiness endpoint checks all three dependencies. Named volumes persist state and uploads.

For local processes, start the dependencies separately, run `alembic -c backend/alembic.ini upgrade head`, start FastAPI with `uvicorn app.main:app --app-dir backend --reload --port 8000`, and start the UI with `pnpm --dir frontend dev`.

## CI

`.github/workflows/ci.yml` runs backend pytest, the deterministic Recall@6 gate, frontend ESLint and TypeScript, and builds both Docker images. Live Gemini scores are not run in public CI. Ragas and retrieval experiment commands write JSON results under `evaluation/results/` and enforce configured thresholds.

## Deployment checklist

- Set `APP_ENV=production`, a generated database password, a restricted `CORS_ALLOWED_ORIGINS`, and Gemini key through a secret manager.
- Add identity/authentication and per-user authorization before exposing any API route.
- Use private network access and TLS for PostgreSQL, Redis, and Qdrant; enable service authentication and backups.
- Move uploaded documents to managed object storage with encryption, lifecycle/retention policy, and recovery testing.
- Pin image digests and dependency lockfiles; run vulnerability scanning and SBOM generation.
- Select and load-test Gemini/reranker models for the target account, throughput, language, and latency budget.
- Run migrations as a controlled deployment step, not concurrently from multiple replicas.
- Configure log retention, alerting, redaction, and service-specific health probes.
- Run the full project checks, live retrieval experiment, and Ragas dataset evaluation against representative licensed research documents.

Production deployment is not performed by this repository. The Docker targets and Compose stack support local development and provide a production-oriented starting point only.
