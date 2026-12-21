# YouTubeAsk.AI

An AI-powered **Retrieval-Augmented Generation (RAG)** backend built with FastAPI, Celery, and `pgvector` for semantic search and question answering over YouTube videos. It asynchronously turns video transcripts into vector embeddings, retrieves relevant context via cosine similarity, and generates grounded LLM answers with exact timestamp citations.

## 1. Project Overview

Long technical and educational videos make it hard to locate specific concepts or revisit details quickly. **YouTubeAsk.AI** solves this by indexing YouTube video transcripts into semantic vector chunks (`pgvector`) and exposing a REST API for multi-turn, citation-backed question answering.

**Engineering focus:**
- Async FastAPI (`AsyncSession`) paired with sync Celery workers (`Session`) sharing PostgreSQL.
- Atomic DB task claiming, bounded exponential-backoff retries, and idempotent vector writes.
- Conversation-scoped `pgvector` retrieval over `READY` videos with atomic message persistence.

## Demo Video

[![Watch the YouTubeAsk.AI Demo](https://img.youtube.com/vi/tmg9K706Bzk/hqdefault.jpg)](https://www.youtube.com/watch?v=tmg9K706Bzk)

Watch the walkthrough on YouTube: [YouTubeAsk.AI Demo](https://www.youtube.com/watch?v=tmg9K706Bzk)

## 2. Key Features

- **JWT Authentication:** User signup and login with Argon2 password hashing (`pwdlib`) and HS256 JWT bearer tokens (`PyJWT`), enforcing strict per-user resource isolation.
- **Video Ingestion:** Validates single-video YouTube URLs (rejecting playlists), enforces a 5-video-per-conversation limit and duplicate checks, and queues processing (`202 Accepted`).
- **Asynchronous Processing:** Celery + Redis workers extract video metadata (oEmbed) and captions (with automatic fallback to non-English transcripts when English is absent).
- **Timestamped Chunking & Embeddings:** Cleans transcript segments, groups them into bounded chunks preserving `start_time` and `end_time`, and generates embeddings via an OpenAI-compatible API.
- **pgvector Similarity Search:** Stores embeddings in PostgreSQL with an HNSW cosine-distance index (`vector_cosine_ops`) for fast filtered retrieval.
- **RAG Question Answering:** Combines recent conversation history with top-k retrieved transcript excerpts to generate grounded LLM answers and `{video_id, chunk_id, start_time, end_time}` citations.
- **Cursor-Based Pagination:** Keyset pagination over `(created_at, id)` for chronological message history.

## 3. Tech Stack

| Layer | Technology |
|---|---|
| API Framework | Python 3.12, FastAPI, Pydantic Settings, HTTPX |
| Database & Vector Store | PostgreSQL 16, `pgvector` (HNSW), SQLAlchemy 2 (`asyncpg` + `psycopg`), Alembic |
| Background Queue | Celery, Redis |
| Auth & Security | `PyJWT`, `pwdlib[argon2]` |
| External Integrations | `youtube-transcript-api`, YouTube oEmbed, OpenAI-compatible Embeddings & LLM APIs |
| Tooling & CI | Docker Compose, Pytest (`pytest-asyncio`), Ruff, GitHub Actions |

## 4. System Architecture

```mermaid
flowchart LR
    Client["Client / Frontend"] --> API["FastAPI App (AsyncSession)"]
    API --> DB[("PostgreSQL 16 + pgvector")]
    API --> Redis[("Redis Broker")]
    API --> Emb["Embeddings API"]
    API --> LLM["LLM API"]

    Redis --> Worker["Celery Worker (Sync Session)"]
    Worker --> YT["YouTube Transcript & oEmbed"]
    Worker --> Emb
    Worker --> DB
```

## 5. Core Workflows

### Video Ingestion & Background Processing

```mermaid
flowchart TD
    A["POST /conversations/{id}/videos"] --> B["Validate Ownership, URL, Limit (5), Duplicates"]
    B --> C["Insert Video (QUEUED) & Enqueue Task"]
    C --> D["Return 202 Accepted"]
    C --> E["Celery Worker: Atomic Claim (QUEUED -> PROCESSING)"]
    E --> F["Fetch Metadata & Transcript (with language fallback)"]
    F --> G["Clean & Chunk with Timestamps"]
    G --> H["Generate Embeddings & Replace Chunks in pgvector"]
    H --> I["Mark Video READY"]
    F -. "Permanent Error (e.g. No Captions)" .-> J["Mark Video FAILED"]
    F -. "Transient Error" .-> K["Retry with Exponential Backoff (max 3)"]
    K -. "Exhausted" .-> J
```

### RAG Question-Answering Flow

```mermaid
flowchart TD
    A["POST /conversations/{id}/messages"] --> B["Validate Ownership & >= 1 READY Video (else 409)"]
    B --> C["Load Recent History & Embed Question"]
    C --> D["pgvector Cosine Search (READY videos in conversation)"]
    D --> E["Build Grounded Prompt & Call LLM"]
    E --> F["Save USER + ASSISTANT Messages & Citations Atomically"]
    F --> G["Return 201 Created"]
```

## 6. Project Structure

```text
├── alembic/                 # Database migrations (pgvector extension + initial schema)
├── app/
│   ├── api/
│   │   ├── deps.py          # Bearer JWT auth dependency (get_current_user)
│   │   └── v1/              # Route handlers (health, auth, conversations, videos, messages)
│   ├── clients/             # YouTube, Embeddings, and LLM HTTP clients
│   ├── core/                # Settings, DatabaseManager, RedisManager, Security, Logging, Exceptions
│   ├── models/              # SQLAlchemy ORM models
│   ├── schemas/             # Pydantic request/response schemas
│   ├── services/            # Auth, Conversation, Video, VideoProcessing, QA, Message, VectorStore
│   ├── workers/             # Celery app entrypoint and process_video task
│   └── main.py              # FastAPI app factory, CORS, request-ID logging, exception handlers
├── tests/
│   ├── unit/                # Unit & mocked API tests
│   └── integration/         # End-to-end PostgreSQL + pgvector integration test
├── docker-compose.yml       # postgres (pgvector), redis, api, celery_worker
├── Dockerfile               # Python 3.12 container image
└── pyproject.toml           # Dependencies, Pytest, and Ruff configuration
```

## 7. API Endpoints

Base prefix: `/api/v1` (all endpoints except `/health`, `/auth/signup`, and `/auth/login` require `Authorization: Bearer <token>`).

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Service liveness check |
| `POST` | `/api/v1/auth/signup` | Register a new user account |
| `POST` | `/api/v1/auth/login` | Authenticate and receive a JWT access token |
| `POST` | `/api/v1/conversations` | Create a conversation |
| `GET` | `/api/v1/conversations` | List user conversations (`updated_at DESC`) |
| `GET` | `/api/v1/conversations/{conversation_id}` | Get conversation details and video statuses |
| `DELETE` | `/api/v1/conversations/{conversation_id}` | Delete a conversation (cascades to child records) |
| `POST` | `/api/v1/conversations/{conversation_id}/videos` | Queue a YouTube video for background processing |
| `POST` | `/api/v1/conversations/{conversation_id}/messages` | Ask a question and receive a cited AI answer |
| `GET` | `/api/v1/conversations/{conversation_id}/messages` | Fetch cursor-paginated message history |

## 8. Database Design

PostgreSQL stores relational data and vector embeddings across **5 tables** with `ON DELETE CASCADE` foreign keys:

- `users` — User accounts and credentials (`email` unique).
- `conversations` — User-owned chat sessions (`(user_id, updated_at DESC)` index).
- `videos` — Attached YouTube videos (max 5 per conversation, unique `(conversation_id, youtube_video_id)`), metadata, and processing `status` (`QUEUED`, `PROCESSING`, `READY`, `FAILED`).
- `transcript_chunks` — Cleaned timestamped segments and `VECTOR(1536)` embeddings indexed with `pgvector` HNSW (`vector_cosine_ops`).
- `messages` — `USER` and `ASSISTANT` messages with `JSONB` timestamp citations (`(conversation_id, created_at DESC, id DESC)` index for cursor pagination).

## 9. Getting Started

### Prerequisites
- Docker & Docker Compose
- Python 3.12+ (for local migrations, linting, and tests)
- API keys for an OpenAI-compatible Embeddings and LLM provider

### Setup & Run

1. **Create `.env` from `.env.example`:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Set `EMBEDDING_API_KEY`, `LLM_API_KEY`, and a strong `JWT_SECRET_KEY`.

2. **Start PostgreSQL, Redis, FastAPI, and Celery Worker:**
   ```powershell
   docker compose up -d --build
   ```

3. **Apply Alembic migrations:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   .\.venv\Scripts\alembic.exe upgrade head
   ```

4. **Explore the API:**
   - Health check: `http://localhost:8000/api/v1/health`
   - Swagger UI: `http://localhost:8000/docs`

## 10. Testing

Run the full test suite (unit tests + live PostgreSQL/`pgvector` integration test) and linter:

```powershell
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\ruff.exe check .
```

GitHub Actions (`.github/workflows/ci.yml`) runs Ruff, Docker Compose validation, `alembic upgrade head`, and `pytest` on pushes and pull requests to `main` and `staging`.

## 11. Future Improvements

- Streaming LLM responses over Server-Sent Events (SSE)
- Audio transcription fallback (e.g., Whisper) for videos without captions
- Per-user rate limiting and API quota controls
- Playlist ingestion and multi-video source filtering per question
