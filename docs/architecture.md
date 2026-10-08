# Architecture and request flow

## Ingestion

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as FastAPI
  participant P as Parser / Chunker
  participant D as PostgreSQL
  participant G as Gemini embeddings
  participant Q as Qdrant
  U->>A: Upload PDF, Markdown, or text
  A->>P: Validate, parse, clean, preserve structure
  P->>D: Persist source metadata, extracted text, chunks, job
  A->>G: Batch embed chunk text
  G-->>A: Vectors
  A->>Q: Upsert vectors and metadata payload
  A->>D: Mark document/job ready
  A-->>U: Status and passage count
```

The original file and extracted text are stored under a document-specific directory. The database stores its bounded metadata, source identity, processing state, and chunk/page/section metadata. Qdrant payloads retain document and source identifiers so filters and citations can be reconstructed.

## Question answering

The typed LangGraph workflow analyzes and may rewrite the query, runs BM25 and Qdrant retrieval, fuses candidate ranks, reranks, builds bounded context, generates with Gemini, verifies citations, and returns an uncertainty response if all claims are removed. Each node has a single responsibility. Retrieval and generation timing is written to JSON logs without document text or prompts.

The standard endpoint is `POST /api/qa/ask`. `POST /api/qa/stream` uses Gemini's streaming API when available. Partial sentences pass the citation verifier before SSE emission; a final event carries the persisted response and source metadata. The UI only renders these verified deltas.

## Persistence and transient state

- PostgreSQL is canonical for documents, chunks, jobs, collections, conversations, messages, and citations.
- Qdrant stores dense vectors and filterable source metadata.
- Redis stores hashed cache keys, query embeddings, answer cache entries, expiring ingestion state, and per-client rate-limit counters. Cache keys include model/prompt/retrieval-affecting configuration; document and collection changes invalidate answers.
- Upload directories are a local storage adapter and a named Compose volume. The adapter can be replaced by object storage without changing retrieval contracts.

## Observability

Every HTTP response returns `X-Request-ID`; valid client UUIDs are retained, otherwise one is generated. JSON request logs include method, route path, status, and total latency. Retrieval, reranking, Gemini latency, and Redis hit/miss events are logged with stage/query identifiers. Exceptions are returned as safe messages; no prompt, source body, or secret is logged.
