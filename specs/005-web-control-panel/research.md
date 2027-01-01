# Research

## Unknowns & Clarifications

1.  **Server-Sent Events (SSE) vs WebSockets**:
    *   **Decision**: SSE (Server-Sent Events).
    *   **Rationale**: We only need one-way communication (server -> client) for log streaming. SSE is simpler to implement over HTTP/1.1 and works natively with FastAPI (`StreamingResponse`). WebSockets are overkill for this use case and introduce more state management complexity.
    *   **Alternatives considered**: WebSockets (rejected due to complexity), Polling (rejected due to latency/inefficiency).

2.  **Config Migration Strategy**:
    *   **Decision**: "Hybrid" approach. On startup, check if DB has config. If not, load from `config/args.py` (the source of truth for defaults) and seed the DB. The application then always reads from DB (or falls back to code defaults if DB entry missing).
    *   **Rationale**: Ensures backward compatibility and easy initialization.
    *   **Alternatives considered**: Manual entry (too tedious), JSON file (less robust than SQLite for concurrent reads/writes).

3.  **Task Output Capture**:
    *   **Decision**: Custom `logging.Handler` attached to the root logger during task execution.
    *   **Rationale**: Python's `logging` module is thread-safe. A custom handler can push log records into an `asyncio.Queue` which the SSE endpoint consumes.
    *   **Alternatives considered**: Redirecting `stdout`/`stderr` (messy with `uvicorn`/`fastapi` running in same process).

4.  **Security**:
    *   **Decision**: `OAuth2PasswordBearer` flow (standard in FastAPI) with JWT tokens stored in HttpOnly cookies (for UI access) or Authorization header (for API).
    *   **Rationale**: Standard, secure, well-supported by FastAPI ecosystem.