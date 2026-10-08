# ResearchGPT

ResearchGPT is an evidence-first research workspace. It ingests papers and public web pages, retrieves relevant passages with lexical and semantic search, reranks evidence, and returns answers with citations that are checked against the retrieved text.

## Architecture

```mermaid
flowchart LR
  User[Researcher] --> UI[Next.js workspace]
  UI --> API[FastAPI]
  API --> Ingest[Parse / clean / chunk]
  Ingest --> PG[(PostgreSQL metadata)]
  Ingest --> GeminiE[Gemini embeddings]
  GeminiE --> Qdrant[(Qdrant vectors)]
  API --> Redis[(Redis cache / rate limits / job state)]
  API --> Retrieve[BM25 + vector hybrid search]
  Retrieve --> Rank[Cross-encoder reranking]
  Rank --> Context[Bounded source context]
  Context --> Graph[LangGraph]
  Graph --> GeminiG[Gemini generation]
  GeminiG --> Verify[Citation verification]
  Verify --> UI
```

| Area | Technology | Purpose |
|---|---|---|
| API and persistence | FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL | Typed REST endpoints and durable document/conversation metadata |
| Retrieval | Qdrant, BM25, sentence-transformers | Dense, lexical, hybrid search and configurable reranking |
| Generation | Gemini, LangGraph | Selective query rewriting, grounded answer generation, citation and evidence checks |
| Cache/state | Redis | Query embeddings, answers, temporary processing state, and rate limits |
| Frontend | Next.js, React, TypeScript, Tailwind CSS | Document library, PDF/text reader, source-linked chat, collections, conversation history, and SSE updates |
| Quality | pytest, Ragas, GitHub Actions | Unit/API checks, a 50-question retrieval fixture, Ragas scoring, and quality thresholds |

See [architecture notes](docs/architecture.md), [security and limitations](docs/security.md), and [operations](docs/operations.md).

## Requirements

- Python 3.12+
- Node.js 22+ and pnpm 11.25+
- PostgreSQL 17, Redis 7, and Qdrant 1.19 for the full workflow
- A Gemini API key for embeddings and answer generation

## Local setup

From the repository root in PowerShell:

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
pnpm --dir frontend install --frozen-lockfile
```

Set `GEMINI_API_KEY` in `.env`, then start PostgreSQL, Redis, and Qdrant using Docker Compose (recommended) or your local service manager. Start the backend and frontend in separate terminals:

```powershell
alembic -c backend\alembic.ini upgrade head
uvicorn app.main:app --app-dir backend --reload --port 8000
```

```powershell
pnpm --dir frontend dev
```

The frontend is at [http://localhost:3000](http://localhost:3000), the API at [http://localhost:8000](http://localhost:8000), API docs at [http://localhost:8000/docs](http://localhost:8000/docs), liveness at `/api/health`, and dependency readiness at `/api/health/ready`.

## Docker Compose

The checked-in Compose file is for local development. Copy `.env.example` first, put a Gemini key in `.env`, then run:

```powershell
docker compose -f infrastructure\docker-compose.yml up --build
```

Compose starts the frontend, backend, PostgreSQL, Redis, and Qdrant; waits for PostgreSQL and Redis health and Qdrant startup; applies Alembic migrations before starting FastAPI; and persists database, Redis, Qdrant, and uploaded source data in named volumes. Local ports are bound to loopback. The example PostgreSQL password is for local use only.

## Main workflow

1. Create or select a collection and upload a PDF, Markdown, or UTF-8 text file. A public HTTP(S) web page can also be ingested through `POST /api/documents/web`.
2. The backend parses, cleans, chunks, embeds, and indexes the source. The document list shows its status and passage count.
3. Ask a question in the workspace. LangGraph classifies and selectively rewrites follow-up queries, retrieves from BM25 and Qdrant, fuses and reranks results, builds bounded context, and calls Gemini.
4. Unsupported or uncited claims are removed. The UI streams verified sentences and shows source cards; selecting a PDF citation opens the corresponding page.
5. Conversation turns and citation metadata are stored in PostgreSQL. Redis holds bounded cache and transient state.

Useful endpoints include `POST /api/documents/upload`, `POST /api/documents/web`, `GET /api/documents`, `DELETE /api/documents/{id}`, collection CRUD under `/api/collections`, `POST /api/qa/ask`, `POST /api/qa/stream`, conversation history under `/api/conversations`, and persisted Ragas evaluations at `POST /api/evaluation/run`.

## Tests and evaluation

```powershell
$env:PYTHONPATH = "backend"
python -m pytest -q backend\tests
pnpm --dir frontend lint
pnpm --dir frontend build
pnpm --dir frontend exec tsc --noEmit
python evaluation\scripts\quality_gate.py
```

The deterministic synthetic golden set has 50 QA items and 15 evidence passages. The CI BM25 baseline gate requires Recall@6 to meet `EVALUATION_RECALL_THRESHOLD` (default 0.80). Run the actual vector/hybrid/reranker comparison with configured Gemini, PostgreSQL, and Qdrant using `python evaluation\scripts\run_retrieval_experiments.py`. For generated-answer Ragas metrics, provide a JSON array with `question`, `answer`, `contexts`, and `reference`, then run `python evaluation\scripts\run_ragas_eval.py answers.json`. Ragas live scoring requires Gemini credentials/network access; CI does not fabricate model scores.

## Configuration

See `.env.example`. Important settings include Gemini models and key, database/Redis/Qdrant URLs, upload limit, chunk size and overlap, vector/BM25/hybrid top K, reranker model, context token cap, conversation history limit, CORS origins, Redis cache/rate-limit settings, and evaluation thresholds. The API key is kept in a `SecretStr` and is never returned in health responses or logs.

## Known limitations

- The evaluation corpus is synthetic and validates retrieval regressions, not scientific answer quality. Live vector/reranker and Ragas measurements require configured services and Gemini credentials.
- Scanned PDFs need OCR, which is not included.
- Authentication, per-user authorization, managed object storage, and a production secret manager are not included. The current API is intended for a trusted local workspace; do not expose it publicly without an identity layer and deployment-specific controls.
- Citation verification is a conservative lexical support check. It reduces unsupported statements but is not a substitute for expert review.
- Docker was not required for local development; use the production checklist before deployment.
