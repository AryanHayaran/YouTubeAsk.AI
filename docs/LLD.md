# **YouTubeAsk.AI — Low-Level Design (LLD) v1.0**

This is our current LLD draft based on the components and design decisions we have discussed. We'll keep it simple and avoid unnecessary classes or abstractions.

## **1. LLD objectives**

- Define application components and their responsibilities.
- Define how components communicate.
- Identify important classes, methods and relationships.
- Show how FastAPI, Celery, Redis, PostgreSQL and pgvector work together.
- Keep the implementation manageable for the initial version.

## **2. Core components**

We have finalized the following 10 components.

| #  | Component                    | Responsibility                                                                                              |
| -- | ---------------------------- | ----------------------------------------------------------------------------------------------------------- |
| 1  | **AuthService**              | Handles signup and login business logic.                                                                    |
| 2  | **Security**                 | Password hashing, password verification, JWT generation and token validation.                               |
| 3  | **ConversationService**      | Creates, fetches and deletes conversations.                                                                 |
| 4  | **VideoService**             | YouTube URL validation, video ID extraction, video ingestion (`QUEUED`) and task enqueueing.               |
| 5  | **VideoProcessingService**   | Fetches metadata & transcripts, cleans text, creates timestamped chunks and generates embeddings via Celery.|
| 6  | **QuestionAnsweringService** | Handles query embeddings, retrieval, prompt construction, LLM response and citations.                       |
| 7  | **MessageService**           | Saves messages and fetches conversation history.                                                            |
| 8  | **DatabaseManager**          | Manages PostgreSQL connections and creates SQLAlchemy sessions.                                             |
| 9  | **RedisManager**             | Manages Redis connection and Celery broker configuration/access.                                            |
| 10 | **VectorStore**              | Stores transcript embeddings and performs similarity searches using pgvector.     

## 3. Component architecture diagram

``` mermaid
flowchart TB
    USER["User / Frontend"]

    subgraph FASTAPI["FastAPI Application"]
        API["API Endpoints"]

        AUTH["AuthService"]
        SEC["Security"]
        CONV["ConversationService"]
        VIDEO["VideoService"]
        QA["QuestionAnsweringService"]
        MSG["MessageService"]
    end

    subgraph BACKGROUND["Background Processing"]
        REDIS["RedisManager / Redis Broker"]
        CELERY["Celery Worker"]
        VP["VideoProcessingService"]
    end

    subgraph DATABASE["Database Management"]
        DBM["DatabaseManager"]
        VS["VectorStore"]
        PG[("PostgreSQL + pgvector")]
    end

    YT["YouTube Transcript API"]
    EMB["Embedding API"]
    LLM["LLM API"]

    USER --> API

    API --> AUTH
    AUTH --> SEC
    API --> CONV
    API --> VIDEO
    API --> QA
    API --> MSG

    VIDEO --> REDIS
    REDIS --> CELERY
    CELERY --> VP

    VP --> YT
    VP --> EMB
    QA --> EMB
    QA --> LLM

    AUTH --> DBM
    CONV --> DBM
    VIDEO --> DBM
    VP --> DBM
    QA --> DBM
    MSG --> DBM

    VP --> VS
    QA --> VS

    DBM --> PG
    VS --> PG
```

## 4. Design patterns

We agreed on three patterns.

  -----------------------------------------------------------------------
  Pattern                 Implementation          Why
  ----------------------- ----------------------- -----------------------
  **Factory Pattern**     DatabaseManager         Creates AsyncSession
                                                  for FastAPI and
                                                  synchronous Session for
                                                  Celery workers.

  **Producer--Consumer    Celery + Redis          Processes video
  Pattern**                                       ingestion
                                                  asynchronously without
                                                  blocking API requests.

  **Strategy Pattern**    Embedding provider      Allows switching
                          abstraction (optional)  embedding providers in
                                                  the future.
  -----------------------------------------------------------------------

### Factory Pattern --- DatabaseManager

``` mermaid
classDiagram
    class DatabaseManager {
        +create_async_session()
        +create_sync_session()
    }
    class AsyncSession {
        FastAPI
    }
    class SyncSession {
        Celery Worker
    }
    DatabaseManager ..> AsyncSession : creates
    DatabaseManager ..> SyncSession : creates
```

Both session types connect to the same PostgreSQL database.

### Producer--Consumer Pattern --- Video processing

``` mermaid
flowchart LR
    A["VideoService"]
    B["Task Producer"]
    C[("Redis")]
    D["Celery Worker"]
    E["VideoProcessingService"]
    A --> B --> C --> D --> E
```

### Strategy Pattern --- Embedding provider

This is optional and can be introduced when we support multiple
embedding providers.

``` mermaid
classDiagram
    class EmbeddingStrategy {
        +generate_embeddings()
    }
    class EmbeddingProviderA {
        +generate_embeddings()
    }
    class EmbeddingProviderB {
        +generate_embeddings()
    }
    EmbeddingStrategy <|.. EmbeddingProviderA
    EmbeddingStrategy <|.. EmbeddingProviderB
```


## **5. Component responsibilities and interactions**

| Component                | Main dependencies                                                   |
| ------------------------ | ------------------------------------------------------------------- |
| AuthService              | Security, DatabaseManager                                           |
| Security                 | Password hashing and JWT utilities                                  |
| ConversationService      | DatabaseManager                                                     |
| VideoService             | DatabaseManager, RedisManager                                       |
| VideoProcessingService   | DatabaseManager, VectorStore, YouTube Transcript API, Embedding API |
| QuestionAnsweringService | DatabaseManager, VectorStore, Embedding API, LLM API                |
| MessageService           | DatabaseManager                                                     |
| DatabaseManager          | PostgreSQL, SQLAlchemy                                              |
| RedisManager             | Redis, Celery                                                       |
| VectorStore              | PostgreSQL + pgvector                                               |


## **6. Database session management**

We will use two SQLAlchemy session types:

  Caller          Session        Usage
  --------------- -------------- ---------------------------------------
  FastAPI         AsyncSession   API and question-answering operations
  Celery Worker   Session        Background video processing

Both use the same PostgreSQL database.

`VectorStore` will use the appropriate session supplied by its caller
for pgvector operations. It is not a separate database.

## **7. Final LLD status**

**Current status:** Finalized v1.0. All 10 core components, session split (`AsyncSession` for FastAPI, sync `Session` for Celery), and error-handling/retry boundaries are locked for implementation.
