# Document Insights API

A production-quality backend service that accepts document text, processes it asynchronously (simulated AI summarisation), and returns structured summaries. Built to demonstrate API design, data modelling, async processing, caching, and production readiness.

---

## Table of Contents

1. [Tech Stack](#tech-stack)
2. [Features](#features)
3. [Project Structure](#project-structure)
4. [API Reference](#api-reference)
5. [Setup — Local Development](#setup--local-development)
6. [Setup — Docker (recommended)](#setup--docker-recommended)
7. [Running Tests](#running-tests)
8. [Environment Variables](#environment-variables)
9. [Design Decisions](#design-decisions)
10. [Known Limitations & Future Improvements](#known-limitations--future-improvements)

---

## Tech Stack

| Category | Tool / Library | Version |
|---|---|---|
| Language | Python | 3.11+ |
| Web Framework | FastAPI | 0.111.1 |
| ASGI Server | Uvicorn | 0.30.1 |
| Database | MongoDB (PyMongo) | 4.7.3 |
| Cache / Queue | Redis | 5.0.6 |
| Config | Pydantic Settings | 2.3.4 |
| Validation | Pydantic | 2.7.4 |
| HTTP Client (tests) | HTTPX | 0.27.0 |
| Test Framework | pytest | 8.2.2 |
| In-memory Redis (tests) | fakeredis | 2.23.2 |
| In-memory MongoDB (tests) | mongomock | 0.4.1 |
| Containerisation | Docker / Docker Compose | — |

---

## Features

- **Async document processing** — background worker picks up queued documents, simulates AI work (10–30 s), and writes a mock summary.
- **Per-user rate limiting** — max 3 concurrent documents in `queued` or `processing` state per user. Enforced atomically via a Redis Lua script (no TOCTOU race).
- **Content-based caching** — identical content (same SHA-256 hash) returns the cached summary immediately without re-processing. 24-hour TTL.
- **Graceful Redis degradation** — if Redis is unavailable, the API continues to function (rate limiting is bypassed; cache is skipped).
- **Retry with exponential backoff** — failed jobs are re-queued up to 3 times. A `retry_after` timestamp (2 s, 4 s, 8 s) is written to the document; the worker skips it until the window opens, freeing the thread immediately rather than sleeping.
- **Concurrent duplicate submission protection** — a Redis `SETNX` lock prevents two simultaneous identical submissions from both entering the queue.
- **Structured JSON logging** — every request and worker event emits a JSON log line with `request_id`, `duration_ms`, and relevant context.
- **Health check endpoint** — reports MongoDB and Redis connectivity with latency.
- **REST-compliant API** — `201 Created` + `Location` header on resource creation, consistent error response schema, correct status codes throughout.

---

## Project Structure

```
DI-API/
├── app.py                       # FastAPI app factory + lifespan (startup/shutdown)
├── main.py                      # Uvicorn entrypoint
├── worker/
│   └── main.py                  # Standalone worker process entrypoint
├── src/
│   ├── config/
│   │   ├── settings.py          # Pydantic BaseSettings (all env vars)
│   │   └── constants.py         # DocumentStatus enum, Redis key prefixes
│   ├── core/
│   │   ├── logger.py            # AppLogger — JSON singleton logger
│   │   ├── exceptions.py        # Custom exception hierarchy
│   │   ├── exception_handlers.py # ExceptionHandlerRegistry
│   │   └── security.py          # SecurityUtils (SHA-256 hashing)
│   ├── db/
│   │   ├── session.py           # MongoDBClient singleton
│   │   └── base.py              # CollectionInitialiser (MongoDB indexes)
│   ├── cache/
│   │   └── redis_client.py      # RedisClient singleton
│   ├── dependencies/
│   │   ├── db.py                # get_db() FastAPI dependency
│   │   └── redis.py             # get_redis() FastAPI dependency (returns None on failure)
│   ├── middleware/
│   │   └── logging.py           # RequestLoggingMiddleware (X-Request-ID, timing)
│   ├── models/
│   │   └── pydantic_models/
│   │       ├── document.py      # Request/Response/Query models
│   │       ├── health.py        # HealthResponse model
│   │       └── error.py         # ErrorResponse model
│   ├── repositories/
│   │   └── document_repository.py  # All MongoDB I/O (DocumentRepository)
│   ├── services/
│   │   ├── document_service.py  # DocumentService (orchestration)
│   │   ├── rate_limit_service.py # RateLimitService (Lua script)
│   │   ├── cache_service.py     # CacheService (summary cache + dedup lock)
│   │   └── worker.py            # DocumentWorker (processing loop + retry)
│   ├── routes/
│   │   └── v1/router.py         # All 4 API endpoints
│   ├── utilities/
│   │   └── pagination.py        # PaginationHelper
│   └── tests/
│       ├── conftest.py          # Shared fixtures (mongomock, fakeredis, TestClient)
│       ├── unit/                # Service-level tests
│       └── integration/         # Endpoint tests via TestClient
├── docs/
│   ├── HLD.md                   # High-Level Design
│   └── LLD.md                   # Low-Level Design
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── pytest.ini
├── .env.example
└── CLAUDE.md                    # Context for AI agents / developers
```

---

## API Reference

### POST `/api/v1/documents`
Submit a document for async processing.

**Request body:**
```json
{
  "user_id": "user_abc123",
  "title": "Q3 Financial Report",
  "content": "The document content goes here..."
}
```

**Responses:**

| Status | Condition |
|---|---|
| `201 Created` | Document accepted (status: `queued`) or cache hit (status: `completed`) |
| `409 Conflict` | Concurrent identical submission already in progress |
| `422 Unprocessable Entity` | Validation failure |
| `429 Too Many Requests` | User has 3 documents already in `queued`/`processing` state |

---

### GET `/api/v1/documents/{document_id}`
Poll document processing status.

**Responses:**

| Status | Condition |
|---|---|
| `200 OK` | Document found — returns status + summary (if completed) |
| `404 Not Found` | No document with that ID |
| `422 Unprocessable Entity` | Invalid 24-char hex ObjectId format |

---

### GET `/api/v1/users/{user_id}/documents`
List documents for a user with pagination and optional status filter.

**Query parameters:** `page` (default: 1), `page_size` (default: 10, max: 100), `status` (optional: `queued` | `processing` | `completed` | `failed`)

---

### GET `/api/v1/health`
Health check — returns MongoDB and Redis connectivity status.

```json
{
  "status": "healthy",
  "mongodb": { "status": "ok", "latency_ms": 1.2 },
  "redis":   { "status": "ok", "latency_ms": 0.4 },
  "timestamp": "2024-06-15T10:00:00Z",
  "version": "1.0.0"
}
```

---

## Setup — Local Development

### Prerequisites
- Python 3.11+
- MongoDB running on `localhost:27017`
- Redis running on `localhost:6379`

```bash
# 1. Clone and enter the project
git clone <repo-url>
cd DI-API

# 2. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy and configure environment variables
cp .env.example .env
# Edit .env as needed (defaults work for local MongoDB + Redis)

# 5. Start the API server
python main.py
# API available at http://127.0.0.1:8000
# Swagger docs at http://127.0.0.1:8000/docs

# 6. Start the worker (separate terminal)
python -m worker.main
```

---

## Setup — Docker (recommended)

Spins up MongoDB, Redis, API, and Worker with a single command.

```bash
# Build and start all services
docker compose up --build

# Run in background
docker compose up --build -d

# Scale the worker horizontally
docker compose up --scale worker=3

# Tear down (preserves volumes)
docker compose down

# Tear down and remove all data
docker compose down -v
```

API available at `http://localhost:8000` — Swagger UI at `http://localhost:8000/docs`.

---

## Running Tests

Tests use `mongomock` (in-memory MongoDB) and `fakeredis` (in-memory Redis) — no external services required in either mode.

### Via Docker Compose (recommended)

```bash
# Run all tests inside a container (uses the test profile)
docker compose --profile test run --rm test

# With coverage report
docker compose --profile test run --rm test python -m pytest --cov=src --cov-report=term-missing

# Unit tests only
docker compose --profile test run --rm test python -m pytest src/tests/unit/

# Integration tests only
docker compose --profile test run --rm test python -m pytest src/tests/integration/
```

The `test` service uses the `test` profile so it is invisible to `docker compose up` and only runs when explicitly invoked.

### Locally (without Docker)

```bash
# Install dependencies (if not already done)
pip install -r requirements.txt

# Run all tests
pytest

# With coverage report
pytest --cov=src --cov-report=term-missing

# Run only unit tests
pytest src/tests/unit/

# Run only integration tests
pytest src/tests/integration/
```

---

## Environment Variables

See [`.env.example`](.env.example) for the full list with descriptions. Key variables:

| Variable | Default | Description |
|---|---|---|
| `MONGODB_URI` | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGODB_DB_NAME` | `di_api` | Database name |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL |
| `HOST` | `127.0.0.1` | API bind host (`0.0.0.0` inside Docker) |
| `PORT` | `8000` | API port |
| `RATE_LIMIT_MAX_CONCURRENT` | `3` | Max queued+processing docs per user |
| `CACHE_SUMMARY_TTL` | `86400` | Summary cache TTL in seconds (24 h) |
| `WORKER_FAILURE_RATE` | `0.10` | Fraction of jobs that randomly fail (10%) |
| `WORKER_MAX_RETRIES` | `3` | Max retry attempts before permanent failure |
| `LOG_LEVEL` | `INFO` | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR` |

---

## Design Decisions

**Why PyMongo (sync) instead of Motor (async)?**
Sync route handlers are simpler to reason about. FastAPI automatically runs `def` route handlers in a thread pool via `anyio`, so there is no concurrency penalty. Motor adds async complexity without meaningful benefit at this scale.

**Why MongoDB as the job queue instead of a Redis List?**
Using `find_one_and_update` keeps the job state and the result in one place. A Redis list would require keeping two systems consistent. MongoDB's atomic `findOneAndUpdate` is the primary race-condition guard — only one worker can claim any given document.

**Why a separate worker container instead of a background asyncio task?**
The worker can fail and restart independently without taking down the API. It can also be scaled horizontally (`--scale worker=3`) with no code changes, and the MongoDB atomic claim prevents duplicate processing at any scale.

**Why a Redis Lua script for rate limiting?**
`GET → check → INCR` is not atomic. A Lua script runs as a single indivisible Redis operation, eliminating the TOCTOU race where two concurrent requests both read the same count, both pass the check, and both increment past the limit.

**Why fail-open when Redis is unavailable?**
A brief Redis outage should not block all document submissions. Rate limiting and caching are performance/safety layers, not hard dependencies. The system degrades gracefully — documents are processed without caching or rate limiting until Redis recovers.

**Content Deduplication & Submission Flow**

Deduplication is based entirely on a **SHA-256 hash of the document content**. The `title` field has no role in deduplication — two submissions with the same title but different content are treated as independent documents, and two submissions with different titles but identical content are treated as duplicates.

The submission pipeline runs these checks in order:

```
POST /documents
│
├─ 1. Cache check (content_hash)
│     Hit  → return cached summary immediately (cached=true, status=completed)
│     Miss → continue
│
├─ 2. In-flight check (content_hash + user_id)
│     Found → return existing document_id + current status (no new queue entry)
│     Not found → continue
│
├─ 3. Concurrent dedup lock  [Redis SETNX on content_hash]
│     Lock held  → 409 Conflict (another request is submitting identical content right now)
│     Lock free  → acquire and continue
│
├─ 4. Rate-limit check  [Redis Lua: atomic check + increment on user_id]
│     At limit  → 429 Too Many Requests (≥3 docs in queued/processing state)
│     Under limit → continue
│
└─ 5. Insert document (status=queued) → release lock → return 201
```

Each check exists for a distinct purpose:

| Check | Protects against |
|---|---|
| Cache (step 1) | Re-processing already-completed content |
| In-flight (step 2) | Sequential re-submissions while a job is still queued/processing |
| Dedup lock (step 3) | Two requests arriving within milliseconds of each other for the same content |
| Rate limit (step 4) | A single user flooding the queue with many different documents |

**Note on title uniqueness:** There is no uniqueness constraint on `title`. A user can submit multiple documents with the same title as long as the content differs. This is intentional — the system is a content processor, not a document-naming service. A per-user title uniqueness index could be added if the product requires it.

---

## Known Limitations & Future Improvements

| Area | Current behaviour | Improvement |
|---|---|---|
| Worker observability | No metrics emitted | Expose Prometheus metrics (queue depth, processing time, failure rate) |
| Auth | None — `user_id` is a plain string | Add JWT-based authentication; derive `user_id` from the token |
| Content size | 50,000 character limit | Store large content in object storage (S3/GCS); keep only the hash in MongoDB |
| Worker scaling | Horizontal scaling works but no visibility into per-worker state | Add a distributed lock registry or use a proper task queue (ARQ, Celery) |
| Stale job recovery | No reconciliation for `processing` docs that never completed (worker crash) | Periodic reconciliation query: re-queue `processing` docs where `processing_started_at < now - threshold` |
| Search | No full-text search on document title/content | Add MongoDB Atlas Search or Elasticsearch |
