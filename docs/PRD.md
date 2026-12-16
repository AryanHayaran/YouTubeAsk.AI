# YouTubeAsk.AI
## Software Requirements Specification (SRS) — Draft v1.0

### 1. Project Overview

**Project Name:** YouTubeAsk.AI

**Purpose:** YouTubeAsk.AI is an AI-powered application that allows users to import YouTube videos, process their transcripts, and ask questions about the video content.

The application converts video content into searchable knowledge using AI and Retrieval-Augmented Generation (RAG).

### 2. Problem Statement

Users consume a large amount of technical and educational content on YouTube. However:
- Finding specific information inside long videos is difficult.
- Revisiting videos to understand a particular concept takes time.
- Searching across previously watched videos is inconvenient.
- Important knowledge gets scattered across multiple videos.

YouTubeAsk.AI aims to solve these problems by providing AI-powered question answering over imported videos.

### 3. Project Scope

The initial version will support:
- Conversation creation and management.
- Single YouTube video URL ingestion attached to a conversation (up to 5 videos per conversation).
- Automatic transcript fetching and video metadata extraction.
- Transcript processing and vector embedding generation.
- AI-powered question answering.
- Conversation and message history.

**Out of Scope (Initial Version):**
- Playlist ingestion.
- Audio transcription for videos without captions.
- Sharing videos or conversations between users.
- Multiple external video platforms.
- Standalone cross-conversation video library.

### 4. Functional Requirements

#### FR-01: User Authentication
- Users can create an account using email and password.
- Users can log in using their credentials.
- The system authenticates users using JWT tokens.
- Users can access only their own data.

#### FR-02: Video Ingestion
- Authenticated users can submit a YouTube video URL to a conversation they own.
- The system validates whether the URL is a supported single-video YouTube URL.
- Each conversation can contain at most 5 videos.
- The system prevents duplicate ingestion of the same video within the same conversation.
- The system creates a queued video record and initiates metadata and transcript processing asynchronously.
- Users can see each video's processing status (`QUEUED`, `PROCESSING`, `READY`, `FAILED`) and metadata (`title`, `channel_name`) via conversation details.

#### FR-03: Transcript Processing
- The background worker extracts video metadata (`title`, `channel_name`) and fetches available YouTube captions/transcripts.
- The transcript is cleaned and divided into smaller chunks.
- Each chunk retains its start and end timestamps.
- The system generates embeddings for transcript chunks.
- The system stores chunks and embeddings for semantic search.
- The system updates the video metadata and status (`READY` or `FAILED`) after processing.

#### FR-04: Conversation Management
- Users can create a new conversation.
- Each conversation belongs to an authenticated user.
- Users can delete their conversations.
- Conversations maintain their message history.

#### FR-05: AI Question Answering
- Users can ask questions about `READY` videos in a conversation they own.
- At least one video in the conversation must be in `READY` status; otherwise the system rejects the request (`409 Conflict`).
- The system retrieves relevant transcript chunks using vector search.
- The system generates answers using an LLM.
- Answers should be grounded in retrieved transcript content.
- If relevant information is unavailable, the system should communicate that clearly.
- Answers should include source video and timestamp citations.

#### FR-06: Message History
- Users can send messages within a conversation.
- The system stores user messages and AI responses.
- Users can retrieve recent messages from a conversation.
- Users can load older messages through pagination.
- Message history should preserve the order of conversation.

#### FR-07: Conversation Videos & Status Visibility
- Users can retrieve a conversation along with its attached videos, metadata, and processing statuses.
- Users cannot access conversations or videos belonging to other users.

### 5. Non-Functional Requirements

#### NFR-01: Security
- Passwords must be securely hashed.
- Protected APIs must require valid authentication.
- User data must remain isolated.

#### NFR-02: Performance
- Video ingestion should return quickly without waiting for transcript processing.
- Transcript fetching, chunking and embedding generation should happen in background workers.
- Database queries should use appropriate indexes.

#### NFR-03: Reliability
- Failed background jobs should support retries.
- Duplicate requests should not create duplicate processing records.
- Processing failures should be recorded with meaningful error messages.

#### NFR-04: Scalability
- Background processing should be independent of API request handling.
- The architecture should allow worker concurrency to increase when required.

#### NFR-05: Maintainability
- The backend should follow a modular architecture.
- Business logic should be separated from API routes and database access.
- Database schema changes should be managed through migrations.

### 6. Expected User Workflow

1. User signs up or logs in.
2. User creates a conversation.
3. User submits a YouTube video URL to the conversation.
4. System validates the URL, enforces the 5-video limit and duplicate check, and queues the video.
5. Background worker extracts metadata, fetches and processes the transcript, generates embeddings, and marks the video `READY`.
6. Once at least one video in the conversation is `READY`, user asks questions about the videos.
7. System retrieves relevant transcript chunks from `READY` videos in that conversation.
8. LLM generates an answer with timestamp citations, and both user and assistant messages are saved.
9. User can revisit previous conversations and paginated message history.

### 7. Initial Constraints and Assumptions

- Only videos with accessible captions are supported initially.
- Transcript availability is not guaranteed for every YouTube video.
- AI responses depend on the quality and availability of transcript content.
- External LLM and embedding APIs may incur usage costs.
- Video ingestion and AI processing are asynchronous operations.

---

**Document Status:** Finalized  
**Version:** 1.0