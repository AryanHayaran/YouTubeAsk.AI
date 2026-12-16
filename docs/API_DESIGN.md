# YouTubeAsk.AI — API Design v1.0

## 1. API Conventions

**Base URL:** `/api/v1`

**Authentication:** JWT Bearer Token

Protected API header:

```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

**Common conventions:**
- IDs use UUID format.
- Timestamps use UTC ISO 8601 format.
- JSON is used for request and response bodies.
- Users can access only their own resources.
- Pagination is cursor-based for message history.

---

# 2. Authentication APIs

## 2.1 Signup

**POST** `/api/v1/auth/signup`

Registers a new user.

### Request Body

```json
{
  "email": "user@example.com",
  "password": "StrongPassword123"
}
```

### Success Response

**HTTP 201 Created**

```json
{
  "id": "user-uuid",
  "email": "user@example.com",
  "created_at": "2026-12-16T10:30:00Z"
}
```

### Validations
- Email must be valid.
- Email must not already exist.
- Password must satisfy the configured password policy.
- Password must be securely hashed before storage.

---

## 2.2 Login

**POST** `/api/v1/auth/login`

Authenticates a user and returns a JWT access token.

### Request Body

```json
{
  "email": "user@example.com",
  "password": "StrongPassword123"
}
```

### Success Response

**HTTP 200 OK**

```json
{
  "access_token": "jwt-access-token",
  "token_type": "bearer",
  "user": {
    "id": "user-uuid",
    "email": "user@example.com"
  }
}
```

### Validations
- Email must exist.
- Password must match the stored password hash.
- Invalid credentials return an authentication error.

---

# 3. Conversation APIs

## 3.1 Create Conversation

**POST** `/api/v1/conversations`

Creates a new conversation for the authenticated user.

### Request Body

```json
{
  "title": "Python Interview Preparation"
}
```

`title` is optional and can be `null`.

### Success Response

**HTTP 201 Created**

```json
{
  "id": "conversation-uuid",
  "title": "Python Interview Preparation",
  "created_at": "2026-12-16T10:30:00Z",
  "updated_at": "2026-12-16T10:30:00Z"
}
```

### Validations
- User must be authenticated.
- Title must not exceed 255 characters.
- If title is not provided, it remains null initially.

---

## 3.2 Get All Conversations

**GET** `/api/v1/conversations`

Fetches conversations belonging to the authenticated user.

### Request Parameters

No request body.

### Success Response

**HTTP 200 OK**

```json
{
  "conversations": [
    {
      "id": "conversation-uuid-1",
      "title": "Python Interview Preparation",
      "created_at": "2026-12-16T10:30:00Z",
      "updated_at": "2026-12-16T11:30:00Z"
    },
    {
      "id": "conversation-uuid-2",
      "title": "System Design",
      "created_at": "2026-12-15T10:30:00Z",
      "updated_at": "2026-12-15T12:30:00Z"
    }
  ]
}
```

### Rules
- Return only the authenticated user's conversations.
- Return recent conversations first, ordered by `updated_at DESC`.
- This endpoint returns basic conversation information only.

---

## 3.3 Get Conversation Details

**GET** `/api/v1/conversations/{conversation_id}`

Fetches an individual conversation and its attached videos.

### Path Parameter

`conversation_id`: UUID of the conversation.

### Success Response

**HTTP 200 OK**

```json
{
  "id": "conversation-uuid",
  "title": "Python Interview Preparation",
  "created_at": "2026-12-16T10:30:00Z",
  "updated_at": "2026-12-16T11:30:00Z",
  "videos": [
    {
      "id": "video-uuid-1",
      "youtube_video_id": "abc123xyz",
      "title": "Python Internals Explained",
      "channel_name": "Tech Channel",
      "status": "READY",
      "error_message": null,
      "created_at": "2026-12-16T10:35:00Z"
    },
    {
      "id": "video-uuid-2",
      "youtube_video_id": "xyz123abc",
      "title": "Understanding Python GIL",
      "channel_name": "Programming Channel",
      "status": "PROCESSING",
      "error_message": null,
      "created_at": "2026-12-16T10:40:00Z"
    }
  ]
}
```

### Rules
- Validate conversation ownership.
- Include attached videos and their processing statuses.
- Do not include transcript chunks or embeddings.

---

## 3.4 Delete Conversation

**DELETE** `/api/v1/conversations/{conversation_id}`

Deletes a conversation belonging to the authenticated user.

### Path Parameter

`conversation_id`: UUID of the conversation.

### Success Response

**HTTP 204 No Content**

No response body.

### Rules
- Validate conversation ownership.
- Delete associated videos, transcript chunks and messages through database cascade behavior.
- The database foreign-key deletion behavior must be configured accordingly.

---

# 4. Video API

## 4.1 Add YouTube Video

**POST** `/api/v1/conversations/{conversation_id}/videos`

Adds a YouTube video to a conversation and starts asynchronous processing.

### Path Parameter

`conversation_id`: UUID of the conversation.

### Request Body

```json
{
  "youtube_url": "https://www.youtube.com/watch?v=abc123xyz"
}
```

### Success Response

**HTTP 202 Accepted**

```json
{
  "id": "video-uuid",
  "conversation_id": "conversation-uuid",
  "youtube_video_id": "abc123xyz",
  "title": null,
  "channel_name": null,
  "status": "QUEUED",
  "created_at": "2026-12-16T10:35:00Z"
}
```

### Validations
- User must own the conversation.
- URL must be a supported YouTube video URL.
- Only single videos are supported; playlists are not supported.
- Maximum 5 videos per conversation.
- Duplicate video ingestion within the same conversation is not allowed.
- Video must have an accessible transcript to become READY.

### Processing Flow
1. Validate the YouTube URL and extract YouTube video ID.
2. Create video record with `QUEUED` status (`title` and `channel_name` are initially `null`) and update conversation `updated_at`.
3. Enqueue Celery task (worker fetches metadata and transcript asynchronously).
4. Return `202 Accepted` without waiting for metadata or transcript processing.

---

# 5. Message and Question Answering APIs

## 5.1 Ask a Question

**POST** `/api/v1/conversations/{conversation_id}/messages`

Accepts a user question and generates an AI answer using relevant transcript chunks.

### Path Parameter

`conversation_id`: UUID of the conversation.

### Request Body

```json
{
  "content": "Explain how Python's GIL works."
}
```

### Success Response

**HTTP 201 Created**

```json
{
  "user_message": {
    "id": "user-message-uuid",
    "role": "USER",
    "content": "Explain how Python's GIL works.",
    "created_at": "2026-12-16T11:00:00Z"
  },
  "assistant_message": {
    "id": "assistant-message-uuid",
    "role": "ASSISTANT",
    "content": "The Global Interpreter Lock (GIL) is a mechanism in CPython that allows only one thread to execute Python bytecode at a time.",
    "citations": [
      {
        "video_id": "video-uuid-1",
        "chunk_id": "chunk-uuid-1",
        "start_time": 35.5,
        "end_time": 92.0
      }
    ],
    "created_at": "2026-12-16T11:00:05Z"
  }
}
```

### Validations
- User must own the conversation.
- Message content must not be empty.
- Conversation must have at least one video in `READY` status (`409 Conflict` otherwise).
- Only READY videos attached to the conversation are considered for retrieval.
- If no relevant transcript information is available, the assistant should clearly communicate that.
- Citations must refer to retrieved transcript chunks.

### Processing Flow
1. Validate conversation ownership.
2. Verify at least one attached video has `READY` status (`409 Conflict` if none).
3. Fetch relevant conversation history.
4. Generate query embedding.
5. Retrieve relevant transcript chunks from pgvector.
6. Construct the prompt.
7. Call the LLM API.
8. Generate an answer with timestamp citations.
9. Save the `USER` and `ASSISTANT` messages (with citations) together and update conversation `updated_at`.
10. Return both messages.

---

## 5.2 Get Message History

**GET** `/api/v1/conversations/{conversation_id}/messages`

Fetches conversation messages with cursor-based pagination.

### Query Parameters

| Parameter | Required | Description |
|---|---|---|
| `limit` | No | Number of messages to return. Default: 20 |
| `before` | No | Cursor identifying the message before which older messages should be fetched |

Example:

```http
GET /api/v1/conversations/conversation-uuid/messages?limit=20
```

To fetch older messages:

```http
GET /api/v1/conversations/conversation-uuid/messages?limit=20&before=cursor-value
```

### Success Response

**HTTP 200 OK**

```json
{
  "messages": [
    {
      "id": "message-uuid-1",
      "role": "USER",
      "content": "Explain Python GIL.",
      "citations": null,
      "created_at": "2026-12-16T11:00:00Z"
    },
    {
      "id": "message-uuid-2",
      "role": "ASSISTANT",
      "content": "The GIL is a mechanism in CPython...",
      "citations": [
        {
          "video_id": "video-uuid-1",
          "chunk_id": "chunk-uuid-1",
          "start_time": 35.5,
          "end_time": 92.0
        }
      ],
      "created_at": "2026-12-16T11:00:05Z"
    }
  ],
  "pagination": {
    "limit": 20,
    "next_cursor": "cursor-value",
    "has_more": true
  }
}
```

### Rules
- Validate conversation ownership.
- Return messages in chronological order within the returned page.
- Use the cursor to fetch older messages.
- `next_cursor` is null when no older messages remain.
- Default page size is 20; maximum page size is 100.

---

# 6. Common Error Response Structure

All API errors should follow a consistent JSON structure.

```json
{
  "detail": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "Conversation not found."
  }
}
```

### Common HTTP Status Codes

| Status | Meaning | Example |
|---|---|---|
| 200 | OK | Successful GET or login |
| 201 | Created | Signup, conversation creation, message creation |
| 202 | Accepted | Video ingestion accepted |
| 204 | No Content | Conversation deleted |
| 400 | Bad Request | Invalid request or unsupported URL |
| 401 | Unauthorized | Missing or invalid JWT / credentials |
| 403 | Forbidden | Authenticated user lacks permission, if access is explicitly distinguished |
| 404 | Not Found | Resource not found |
| 409 | Conflict | Duplicate email on signup, duplicate video, 5-video limit reached, or no READY videos in conversation |
| 422 | Unprocessable Entity | Request validation failure |
| 500 | Internal Server Error | Unexpected server error |
| 502 | Bad Gateway | External provider failure |

For resources owned by another user, returning 404 instead of revealing their existence is recommended.

---

# 7. Final Endpoint Summary

| # | Method | Endpoint | Purpose |
|---|---|---|---|
| 1 | POST | `/auth/signup` | Register user |
| 2 | POST | `/auth/login` | Login and receive JWT |
| 3 | POST | `/conversations` | Create conversation |
| 4 | GET | `/conversations` | Get all conversations |
| 5 | GET | `/conversations/{conversation_id}` | Get conversation and attached videos |
| 6 | DELETE | `/conversations/{conversation_id}` | Delete conversation |
| 7 | POST | `/conversations/{conversation_id}/videos` | Add YouTube video |
| 8 | POST | `/conversations/{conversation_id}/messages` | Ask question and receive AI answer |
| 9 | GET | `/conversations/{conversation_id}/messages` | Get message history |

**Total: 9 endpoints**

API version: `v1`

Initial scope: Authentication, conversations, video ingestion, AI question answering and message history.

**Design note:** The nested videos in the conversation detail response provide processing-status visibility without adding separate video GET endpoints. Message history uses cursor pagination as required by the PRD.