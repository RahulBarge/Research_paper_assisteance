# ResearchGPT

ResearchGPT is a research workspace foundation for asking evidence-based questions across papers and other sources. This repository is being built in small verified phases; the current Phase 0 provides the application skeleton and local service configuration. Document ingestion, database models, and RAG are not implemented yet.

## Architecture

```mermaid
flowchart LR
  Browser[Next.js + React + TypeScript + Tailwind] --> API[FastAPI]
  API -. configuration prepared .-> Postgres[(PostgreSQL)]
  API -. configuration prepared .-> Redis[(Redis)]
  API -. configuration prepared .-> Qdrant[(Qdrant)]
  API -. future model integration .-> Gemini[Gemini API]
```

The backend keeps HTTP routes, shared configuration, and application entry points in separate modules. PostgreSQL is intended for persistent metadata, Redis for cache and temporary state, and Qdrant for vectors. Phase 0 defines their local service settings; database connections and models are planned for Phase 1.

## Requirements

- Python 3.11 or later
- Node.js 22 or later and pnpm
- Docker Desktop with Docker Compose, for the containerized stack

## Local development

Create the environment file from the example, then install backend and frontend dependencies:

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
pnpm --dir frontend install
```

Start the API and frontend in separate terminals:

```powershell
cd backend
uvicorn app.main:app --reload
```

```powershell
pnpm --dir frontend dev
```

The API is available at `http://localhost:8000`; its health endpoint is `http://localhost:8000/api/health`. The frontend is available at `http://localhost:3000`.

## Docker Compose

Copy `.env.example` to `.env`, then run:

```powershell
docker compose -f infrastructure\docker-compose.yml up --build
```

Compose starts the frontend, backend, PostgreSQL, Redis, and Qdrant. Local database credentials are development defaults; replace them before using a shared environment. The API's Phase 0 health route checks the API process only. Dependency readiness checks are part of Phase 1.

## Configuration

See `.env.example` for the supported settings. The backend validates values at startup and keeps the Gemini API key as a secret value. A Gemini key is optional until model-backed features are implemented.

## Checks

Run the initial API tests with:

```powershell
pytest backend\tests
```

Build and lint the frontend with:

```powershell
pnpm --dir frontend lint
pnpm --dir frontend build
```

## Current scope and limitations

- Phase 0 only: skeleton, configuration, service definitions, health route, and welcome page.
- PostgreSQL, Redis, and Qdrant are described in configuration and Compose; application connections are not wired yet.
- Authentication, rate limits, upload handling, and deployment settings are future work.
- The local Compose credentials are for development only.
