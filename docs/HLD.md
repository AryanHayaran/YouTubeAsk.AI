# YouTubeAsk.AI — High-Level Design
**HLD Draft v1.0**

## 1. System Overview

YouTubeAsk.AI is an AI-powered application where users can:

1. Create conversations.
2. Add up to 5 YouTube videos to each conversation.
3. Process video transcripts asynchronously.
4. Ask questions about videos in a conversation.
5. Receive AI-generated answers grounded in transcript content, with timestamp citations.
6. View previous conversations and messages.

**Core Architecture Principles**
- Video ingestion and processing → Celery background workers.
- Question answering → Async FastAPI request-response pipeline.
- PostgreSQL → Primary database and vector storage.

## 2. Technology Stack

| Component | Technology | Responsibility |
|---|---|---|
| Backend API | FastAPI | REST APIs |
| Language | Python | Application logic |
| ORM | SQLAlchemy | Database access |
| Database | PostgreSQL | Persistent application data |
| Vector extension | pgvector | Embedding storage and similarity search |
| Task queue | Celery | Background task execution |
| Message broker | Redis | Task queue and delivery |
| LLM | External LLM API | Answer generation |
| Embeddings | Embedding API | Generate transcript embeddings |
| HTTP client | HTTPX | Async external API calls |
| Migrations | Alembic | Database schema migrations |
| Containerization | Docker Compose | Local development and services |

## 3. High-Level Architecture

```mermaid
flowchart LR
    U["User / Frontend"]

    subgraph Backend["FastAPI Backend"]
        API["REST API Layer"]
        AUTH["Authentication & Authorization"]
        CONV["Conversation Service"]
        ING["Video Ingestion Service"]
        QA["Question Answering Service"]
        RET["Retrieval Service"]
    end

    subgraph Processing["Background Processing"]
        CEL["Celery Task Producer"]
        REDIS[("Redis Broker")]
        W1["Celery Worker"]
    end

    subgraph External["External Services"]
        YT["YouTube Transcript Provider"]
        EMB["Embedding API"]
        LLM["LLM Provider"]
    end

    subgraph Database["PostgreSQL"]
        DB[("Application Data")]
        VEC[("pgvector")]
    end

    U --> API
    API --> AUTH
    API --> CONV
    API --> ING
    API --> QA

    ING --> DB
    ING --> CEL
    CEL --> REDIS
    REDIS --> W1

    W1 --> YT
    W1 --> EMB
    W1 --> DB
    W1 --> VEC

    CONV --> DB
    QA --> RET
    RET --> VEC
    RET --> DB
    RET --> EMB
    QA --> LLM
    QA --> DB

    API --> U
```

The diagram represents the logical architecture. Service boundaries and database interactions will be refined in the LLD.

### 3.1 FastAPI Application

Responsible for all client-facing APIs.

Main modules:
- Authentication and user management.
- Conversation management.
- Video ingestion.
- Video library and processing status.
- Message management.
- Question answering.

### 3.2 Video Ingestion Service

Responsible for accepting YouTube URLs.

- Validate YouTube URL.
- Verify conversation ownership.
- Check the 5-video conversation limit.
- Check duplicate video constraints.
- Create video record in PostgreSQL with `QUEUED` status.
- Enqueue Celery task.
- Return `202 Accepted`.

The API does not wait for transcript processing.

### 3.3 Celery Background Workers

Responsible for long-running video processing.

**Video Processing Flow**

```mermaid
flowchart TD
    A["Celery Task: process_video(video_id)"]
    B["Claim Video in PostgreSQL"]
    C["Fetch Metadata & Transcript"]
    D["Clean Transcript"]
    E["Create Timestamped Chunks"]
    F["Generate Embeddings"]
    G["Store Chunks and Vectors"]
    H["Update Status: READY"]
    X["Handle Error / Retry"]
    Y["Update Status: FAILED"]

    A --> B
    B --> C
    C --> D
    D --> E
    E --> F
    F --> G
    G --> H

    B -. "Already claimed" .-> Z["Skip duplicate execution"]
    C -. "Failure" .-> X
    F -. "Failure" .-> X
    G -. "Failure" .-> X
    X -->|Retries exhausted or permanent failure| Y
```

**Worker Configuration**

| Setting | Initial Configuration |
|---|---|
| Worker instances | 1 |
| Concurrency | 2–4 |
| Prefetch multiplier | 1 |
| Task acknowledgement | Late acknowledgement |
| Retry policy | Bounded retries with backoff |
| Task execution | One video per task |
| Idempotency | Required |
| Task claiming | Atomic database claim |

Worker instances can be scaled independently when processing demand increases.

### 3.4 Video Processing States and Reliability

| State | Meaning |
|---|---|
| `QUEUED` | Video is accepted and waiting for processing. |
| `PROCESSING` | A worker has claimed the video and is processing it. |
| `READY` | Transcript, chunks and embeddings are saved successfully. |
| `FAILED` | Processing failed permanently or retry attempts were exhausted. |

- PostgreSQL is the source of truth for video status.
- Transient failures are retried according to the retry policy.
- Videos without accessible transcripts are marked `FAILED`.
- Late acknowledgement and re-delivery help recover tasks after worker failure.
- Atomic task claiming and idempotent processing protect against duplicate execution.

### 3.5 Question Answering Service

Question answering runs directly through the async FastAPI pipeline, not through Celery.

**Question Answering Flow**

```mermaid
flowchart TD
    A["User asks question"]
    B["Validate Conversation & Ownership"]
    C["Fetch Conversation Context"]
    D["Generate Query Embedding"]
    E["Retrieve Relevant Chunks from pgvector"]
    F["Build Prompt with Transcript Context"]
    G["Call LLM API"]
    H["Generate Answer with Timestamp Citations"]
    I["Save Messages and Citations"]
    J["Return Answer"]

    A --> B --> C --> D --> E --> F --> G --> H --> I --> J
```

Responsibilities:
1. Validate conversation and user access.
2. Verify at least one attached video has `READY` status (`409 Conflict` otherwise).
3. Fetch relevant conversation history.
4. Generate embedding for the user's question.
5. Search relevant transcript chunks using pgvector (filtered to `READY` videos in the conversation).
6. Construct prompt using retrieved context.
7. Call the LLM asynchronously.
8. Generate an answer with video and timestamp citations.
9. Save user and assistant messages together and update conversation `updated_at`.
10. Return the answer.

**Retrieval restriction:** Only `READY` videos attached to the relevant conversation are included in retrieval.

If the answer cannot be found in retrieved transcript content, the system should communicate that rather than inventing an answer.

### 3.6 Database Layer

PostgreSQL is the primary source of truth. pgvector stores embeddings alongside transcript chunk records.

| Application | SQLAlchemy |
|---|---|
| FastAPI | AsyncSession |
| Celery workers | Synchronous Session |

Both use the same PostgreSQL database.

## 4. Execution Model

| Operation | Execution |
|---|---|
| Signup / Login | FastAPI |
| Create conversation | FastAPI |
| Attach video | FastAPI + Celery |
| Process transcript | Celery |
| Generate embeddings | Celery |
| Get processing status | FastAPI |
| Ask question | Async FastAPI |
| Question embedding | Async FastAPI |
| Vector retrieval | Async FastAPI |
| LLM answer generation | Async FastAPI |
| Get message history | FastAPI |
| Delete conversation | FastAPI |

## 5. Deployment Architecture

```mermaid
flowchart TB
    U["Client"]
    subgraph Docker["Docker Compose"]
        API["FastAPI Container"]
        CW["Celery Worker Container"]
        R[("Redis Container")]
        DB[("PostgreSQL + pgvector Container")]
    end

    YT["YouTube Transcript API"]
    EMB["Embedding API"]
    LLM["LLM API"]

    U --> API
    API --> DB
    API --> R
    R --> CW
    CW --> DB
    CW --> YT
    CW --> EMB
    API --> EMB
    API --> LLM
```

**Initial deployment configuration**

| Service | Initial setup |
|---|---|
| FastAPI | 1 container |
| Celery Worker | 1 container, concurrency 2–4 |
| Redis | 1 container |
| PostgreSQL + pgvector | 1 container |

## 6. Reliability and Scalability Considerations

| Concern | Proposed Solution |
|---|---|
| Worker crash | Late ACK and task re-delivery |
| Duplicate task delivery | Idempotent task processing |
| Same video claimed twice | Atomic database claim |
| API failures | Bounded retries and failure status |
| Long-running tasks | Independent Celery workers |
| Slow LLM responses | Async HTTP calls |
| Large message history | Cursor-based pagination |
| Unauthorized access | User ownership validation |
| Duplicate ingestion | Database uniqueness constraints |
| Large vector dataset | pgvector indexes and filtered retrieval |

