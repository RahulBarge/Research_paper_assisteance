# ResearchGPT

ResearchGPT is a research workspace foundation for asking evidence-based questions across papers and other sources. This repository is being built in small verified phases. Phase 0 established the application skeleton; Phase 1 adds persistent metadata models, repositories, migrations, and dependency readiness checks. Document ingestion and RAG are not implemented yet.

## Architecture

```mermaid
flowchart LR
  Browser[Next.js + React + TypeScript + Tailwind] --> API[FastAPI]
  API -. configuration prepared .-> Postgres[(PostgreSQL)]
  API -. configuration prepared .-> Redis[(Redis)]
  API -. configuration prepared .-> Qdrant[(Qdrant)]
  API -. future model integration .-> Gemini[Gemini API]
```

The backend keeps HTTP routes, shared configuration, database access, models, and repositories in separate modules. PostgreSQL is the persistent metadata store, Redis is reserved for cache and temporary state, and Qdrant is reserved for vectors. The metadata schema is managed by Alembic migrations.

```mermaid
flowchart LR
  Upload[PDF / Markdown / TXT / web page] --> Parse[Parse and clean]
  Parse --> Chunk[Structure-aware chunks]
  Chunk --> Store[(PostgreSQL metadata)]
  Chunk --> Embed[Gemini embeddings]
  Embed --> Qdrant[(Qdrant vector index)]
  Question --> BM25[BM25]
  Question --> Vector[Vector retrieval]
  BM25 --> Fuse[Normalized hybrid fusion]
  Vector --> Fuse
  Fuse --> Rerank[Cross-encoder reranking]
  Rerank --> Context[Deduplicated, bounded context]
  Context --> Graph[LangGraph workflow]
  Graph --> Generate[Grounded Gemini answer]
  Generate --> Verify[Citation verification]
```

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

The document endpoints are `POST /api/documents/upload` (multipart `file`, optional `collection_id`) and `POST /api/documents/web` (`{"url":"https://…"}`). Supported uploads are PDF, Markdown, and UTF-8 text. Web ingestion accepts public HTTP(S) URLs only. Files are limited by `MAX_DOCUMENT_SIZE_BYTES` and stored under `UPLOAD_STORAGE_DIR`. OCR is not enabled; scanned PDFs return a clear extraction error. Uploads are parsed, chunked, embedded, and indexed before returning success; if Gemini or Qdrant is unavailable, the API retains the document and reports a retryable indexing failure.

Ask questions with `POST /api/qa/ask`, for example:

```json
{"question":"What result did the paper report?","document_id":"<document UUID>","top_k":6}
```

Create collections with `POST /api/collections` (`name`, optional `description`), list them with `GET /api/collections`, and inspect or update one with `GET`/`PATCH /api/collections/{id}`. Collection-scoped questions use `collection_id`; the answer response includes a `conversation_id` that can be sent with later questions for bounded conversational memory. Assistant turns and verified citations are stored in PostgreSQL.

Retrieval uses BM25 over PostgreSQL chunks plus Qdrant vector search. Scores are min-max normalized per retriever and fused using `HYBRID_VECTOR_WEIGHT` (default 0.5); the merged candidate pool defaults to 24 before cross-encoder reranking. Reranking falls back to hybrid order if its model cannot load. LangGraph runs query analysis, selective follow-up rewriting, retrieval, reranking, context construction, generation, citation verification, and an evidence quality check. Citation verification removes unsupported or invalidly cited sentences using a conservative lexical overlap check. Answer prompts are versioned under `prompts/answer/`; follow-up rewriting uses `prompts/query_rewrite/`.

Apply database migrations from the repository root after starting PostgreSQL:

```powershell
alembic -c backend\alembic.ini upgrade head
```

## Docker Compose

Copy `.env.example` to `.env`, then run:

```powershell
docker compose -f infrastructure\docker-compose.yml up --build
```

Compose starts the frontend, backend, PostgreSQL, Redis, and Qdrant. Local database credentials are development defaults; replace them before using a shared environment. Apply Alembic migrations before using database-backed features. `/api/health` checks the API process; `/api/health/ready` checks PostgreSQL, Redis, and Qdrant and returns HTTP 503 if any dependency is unavailable.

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

- Metadata persistence and service readiness are implemented; RAG, ingestion, and user-facing data APIs are future phases.
- Health readiness checks verify connectivity only; they do not create collections, run migrations, or inspect data correctness.
- Authentication, rate limits, upload handling, and deployment settings are future work.
- The local Compose credentials are for development only.
