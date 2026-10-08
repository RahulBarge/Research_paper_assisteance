# Security posture and limits

Implemented controls:

- Pydantic validates request payloads and limits questions, page values, collection names, and IDs.
- Upload accepts only PDF, Markdown, and UTF-8 text, enforces a configurable byte cap, checks PDF signatures, and stores sanitized filenames inside a UUID-owned directory.
- Web ingestion allows HTTP(S), resolves and rejects non-public IP addresses, disallows credentials/nonstandard ports, disables redirects and proxy environment variables, bounds response size, and accepts HTML only.
- CORS is restricted to `CORS_ALLOWED_ORIGINS`; responses include a request ID and secure browser headers.
- Redis-backed rate limiting applies to API requests, excluding health and preflight. If Redis is unavailable, development remains available; production fails closed for rate limiting.
- Gemini credentials use Pydantic `SecretStr`; logs and readiness responses omit credentials and document content.
- Document file/text endpoints resolve paths and require them to remain within the configured upload root.
- Docker runs both application containers as non-root and binds local service ports to loopback.

Production work still required: authenticate users, authorize document/collection/conversation ownership, use a secret manager and TLS, enable authenticated/private infrastructure endpoints, apply retention/deletion policies, and review web-fetch DNS rebinding risks with network egress controls. The current API has no user authentication and should only be used in a trusted local environment.
