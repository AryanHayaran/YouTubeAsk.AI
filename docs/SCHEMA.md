# **YouTubeAsk.AI — Final Database Schema (v1.0)**

5 tables finalized

As agreed, we are using PostgreSQL + pgvector and removing the separate `transcripts` table.

## **1. ER diagram**

```mermaid
erDiagram
    USERS ||--o{ CONVERSATIONS : creates
    CONVERSATIONS ||--o{ VIDEOS : contains
    VIDEOS ||--o{ TRANSCRIPT_CHUNKS : contains
    CONVERSATIONS ||--o{ MESSAGES : has

    USERS {
        UUID id PK
        VARCHAR email UK
        VARCHAR password_hash
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    CONVERSATIONS {
        UUID id PK
        UUID user_id FK
        VARCHAR title
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    VIDEOS {
        UUID id PK
        UUID conversation_id FK
        VARCHAR youtube_video_id
        VARCHAR title
        VARCHAR channel_name
        VARCHAR status
        TEXT error_message
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    TRANSCRIPT_CHUNKS {
        UUID id PK
        UUID video_id FK
        INTEGER chunk_index
        TEXT content
        FLOAT start_time
        FLOAT end_time
        VECTOR embedding
    }

    MESSAGES {
        UUID id PK
        UUID conversation_id FK
        VARCHAR role
        TEXT content
        JSONB citations
        TIMESTAMPTZ created_at
    }
```

## **2. Table structures**

### **1.&#x20;**`users`

Stores registered user account information.

| Column          | Data type    | Constraints      |
| --------------- | ------------ | ---------------- |
| `id`            | UUID         | PK               |
| `email`         | VARCHAR(255) | UNIQUE, NOT NULL |
| `password_hash` | VARCHAR(255) | NOT NULL         |
| `created_at`    | TIMESTAMPTZ  | NOT NULL         |
| `updated_at`    | TIMESTAMPTZ  | NOT NULL         |

### **2.&#x20;**`conversations`

Stores conversations created by users.

| Column       | Data type    | Constraints             |
| ------------ | ------------ | ----------------------- |
| `id`         | UUID         | PK                      |
| `user_id`    | UUID         | FK → users.id, NOT NULL |
| `title`      | VARCHAR(255) | NULL                    |
| `created_at` | TIMESTAMPTZ  | NOT NULL                |
| `updated_at` | TIMESTAMPTZ  | NOT NULL                |

Relationship: One user can have multiple conversations.

### **3.&#x20;**`videos`

Stores YouTube video metadata and processing information.

| Column             | Data type    | Constraints                     |
| ------------------ | ------------ | ------------------------------- |
| `id`               | UUID         | PK                              |
| `conversation_id`  | UUID         | FK → conversations.id, NOT NULL |
| `youtube_video_id` | VARCHAR(20)  | NOT NULL                        |
| `title`            | VARCHAR(500) | NULL                            |
| `channel_name`     | VARCHAR(255) | NULL                            |
| `status`           | VARCHAR(20)  | NOT NULL                        |
| `error_message`    | TEXT         | NULL                            |
| `created_at`       | TIMESTAMPTZ  | NOT NULL                        |
| `updated_at`       | TIMESTAMPTZ  | NOT NULL                        |

**Status values:**

- `QUEUED`
- `PROCESSING`
- `READY`
- `FAILED`

Constraints:

- UNIQUE (`conversation_id`, `youtube_video_id`)
- Maximum 5 videos per conversation, enforced by application logic.
- Status restricted to the four values above.

### **4.&#x20;**`transcript_chunks`

Stores cleaned transcript text, timestamps, and embeddings generated during video processing.

| Column        | Data type | Constraints              |
| ------------- | --------- | ------------------------ |
| `id`          | UUID      | PK                       |
| `video_id`    | UUID      | FK → videos.id, NOT NULL |
| `chunk_index` | INTEGER   | NOT NULL                 |
| `content`     | TEXT      | NOT NULL                 |
| `start_time`  | FLOAT     | NOT NULL                 |
| `end_time`    | FLOAT     | NOT NULL                 |
| `embedding`   | VECTOR(D) | NOT NULL                 |

Constraints:

- UNIQUE (`video_id`, `chunk_index`)
- `chunk_index >= 0`
- `start_time >= 0`
- `end_time > start_time`

`D` is the embedding dimension, to be decided when we select the embedding model.

### **5.&#x20;**`messages`

Stores user questions and AI-generated answers.

| Column            | Data type   | Constraints                     |
| ----------------- | ----------- | ------------------------------- |
| `id`              | UUID        | PK                              |
| `conversation_id` | UUID        | FK → conversations.id, NOT NULL |
| `role`            | VARCHAR(20) | NOT NULL                        |
| `content`         | TEXT        | NOT NULL                        |
| `citations`       | JSONB       | NULL                            |
| `created_at`      | TIMESTAMPTZ | NOT NULL                        |

Allowed `role` values:

- `USER`
- `ASSISTANT`

Example `citations`:

```
[
  {
    "video_id": "video-uuid",
    "chunk_id": "chunk-uuid",
    "start_time": 35.5,
    "end_time": 92.0
  }
]
```

## **3. Relationship summary**

| Relationship               | Cardinality       |
| -------------------------- | ----------------- |
| Users → Conversations      | 1 : N             |
| Conversations → Videos     | 1 : N (maximum 5) |
| Videos → Transcript Chunks | 1 : N             |
| Conversations → Messages   | 1 : N             |

## **4. Recommended indexes**

| Table             | Index                                         | Purpose                    |
| ----------------- | --------------------------------------------- | -------------------------- |
| users             | UNIQUE(email)                                 | User lookup/login          |
| conversations     | `(user_id, updated_at DESC)`                  | Recent conversations       |
| videos            | `(conversation_id)`                           | Fetch conversation videos  |
| videos            | UNIQUE `(conversation_id, youtube_video_id)`  | Duplicate prevention       |
| videos            | `(status)`                                    | Processing status lookup   |
| transcript_chunks | UNIQUE `(video_id, chunk_index)`              | Chunk ordering/uniqueness  |
| transcript_chunks | HNSW on `embedding`                           | Vector similarity search   |
| messages          | `(conversation_id, created_at DESC, id DESC)` | Message history pagination |

## **5. Final table overview**

| # | Table               | Responsibility                                |
| - | ------------------- | --------------------------------------------- |
| 1 | `users`             | User accounts                                 |
| 2 | `conversations`     | User conversations                            |
| 3 | `videos`            | YouTube metadata and processing status        |
| 4 | `transcript_chunks` | Transcript content, timestamps and embeddings |
| 5 | `messages`          | Questions, answers and citations              |

**This is the finalized five-table schema based on our decisions.** Delete behavior uses `ON DELETE CASCADE` on `conversations -> videos`, `conversations -> messages`, and `videos -> transcript_chunks` so deleting a conversation removes all related records atomically. The embedding dimension `D` and exact index configuration will be settled when the embedding model is selected.