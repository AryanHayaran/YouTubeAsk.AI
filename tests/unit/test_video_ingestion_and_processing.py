import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.api.v1.videos import get_video_service
from app.clients.youtube_client import (
    PermanentProcessingError,
    TranscriptSegment,
    TransientProcessingError,
    YouTubeClient,
)
from app.core.database import get_db_session
from app.core.exceptions import AppException
from app.main import app
from app.models.conversation import Conversation
from app.models.user import User
from app.models.video import Video, VideoStatus
from app.services.video_processing_service import VideoProcessingService
from app.services.video_service import VideoService


def _make_video_store():
    """In-memory async session mock for conversation + video ingestion tests."""
    conversations: dict[uuid.UUID, Conversation] = {}
    videos: list[Video] = []
    session = AsyncMock()
    pending_add: list[object] = []

    async def scalar(stmt):
        table_name = stmt.get_final_froms()[0].name
        params = stmt.compile().params
        uuid_vals = [v for v in params.values() if isinstance(v, uuid.UUID)]
        str_vals = [v for v in params.values() if isinstance(v, str)]

        if table_name == "conversations" and len(uuid_vals) >= 2:
            cid, uid = uuid_vals[0], uuid_vals[1]
            conv = conversations.get(cid)
            if conv is not None and conv.user_id == uid:
                return conv
            return None

        if table_name == "videos":
            # Count query vs duplicate lookup
            if "count" in str(stmt).lower():
                cid = uuid_vals[0]
                return sum(1 for v in videos if v.conversation_id == cid)
            if uuid_vals and str_vals:
                cid = uuid_vals[0]
                yt_id = str_vals[0]
                for v in videos:
                    if v.conversation_id == cid and v.youtube_video_id == yt_id:
                        return v
        return None

    def add(obj):
        pending_add.append(obj)

    async def commit():
        now = datetime.now(UTC)
        for obj in pending_add:
            if isinstance(obj, Video):
                if obj.id is None:
                    obj.id = uuid.uuid4()
                if obj.created_at is None:
                    obj.created_at = now
                if obj.updated_at is None:
                    obj.updated_at = now
                videos.append(obj)
        pending_add.clear()

    async def refresh(_obj):
        return None

    session.scalar = AsyncMock(side_effect=scalar)
    session.add = MagicMock(side_effect=add)
    session.commit = AsyncMock(side_effect=commit)
    session.refresh = AsyncMock(side_effect=refresh)
    session.rollback = AsyncMock()
    return session, conversations, videos


@pytest.mark.parametrize(
    ("url", "expected_id"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?t=42", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ],
)
def test_extract_youtube_video_id_valid(url: str, expected_id: str) -> None:
    """Valid single-video YouTube URLs extract the expected video ID."""
    assert VideoService.extract_youtube_video_id(url) == expected_id


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/playlist?list=PL123456",
        "https://www.youtube.com/watch?list=PL123456",
        "https://vimeo.com/123456",
        "not-a-url",
        "https://www.youtube.com/watch?v=bad",
    ],
)
def test_extract_youtube_video_id_invalid(url: str) -> None:
    """Playlists, unsupported hosts, and malformed URLs raise 400 INVALID_YOUTUBE_URL."""
    with pytest.raises(AppException) as exc_info:
        VideoService.extract_youtube_video_id(url)

    assert exc_info.value.status_code == 400
    assert exc_info.value.code == "INVALID_YOUTUBE_URL"


def test_add_video_endpoint_validations_and_enqueue() -> None:
    """POST /videos returns 202, enforces 5-video limit, duplicate check, and ownership."""
    session, conversations, videos = _make_video_store()
    now = datetime.now(UTC) - timedelta(minutes=10)
    user_a = User(
        id=uuid.uuid4(),
        email="a@example.com",
        password_hash="hash",
        created_at=now,
        updated_at=now,
    )
    conv_id = uuid.uuid4()
    conversations[conv_id] = Conversation(
        id=conv_id,
        user_id=user_a.id,
        title="Test Conv",
        created_at=now,
        updated_at=now,
    )

    mock_redis = MagicMock()
    service = VideoService(redis_manager=mock_redis)

    async def override_db():
        yield session

    async def override_user():
        return user_a

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_video_service] = lambda: service

    try:
        with TestClient(app) as client:
            # 1. Valid ingestion -> 202 Accepted with title=None, channel_name=None, QUEUED
            resp = client.post(
                f"/api/v1/conversations/{conv_id}/videos",
                json={"youtube_url": "https://www.youtube.com/watch?v=vid00000001"},
            )
            assert resp.status_code == 202
            body = resp.json()
            assert body["youtube_video_id"] == "vid00000001"
            assert body["title"] is None
            assert body["channel_name"] is None
            assert body["status"] == "QUEUED"
            assert conversations[conv_id].updated_at > now
            mock_redis.enqueue_video_processing.assert_called_once_with(uuid.UUID(body["id"]))

            # 2. Duplicate video -> 409 DUPLICATE_VIDEO
            dup_resp = client.post(
                f"/api/v1/conversations/{conv_id}/videos",
                json={"youtube_url": "https://youtu.be/vid00000001"},
            )
            assert dup_resp.status_code == 409
            assert dup_resp.json()["detail"]["code"] == "DUPLICATE_VIDEO"

            # 3. Add 4 more videos to reach the 5-video limit
            for idx in range(2, 6):
                r = client.post(
                    f"/api/v1/conversations/{conv_id}/videos",
                    json={"youtube_url": f"https://youtu.be/vid0000000{idx}"},
                )
                assert r.status_code == 202

            # 4. 6th video -> 409 VIDEO_LIMIT_REACHED
            limit_resp = client.post(
                f"/api/v1/conversations/{conv_id}/videos",
                json={"youtube_url": "https://youtu.be/vid00000006"},
            )
            assert limit_resp.status_code == 409
            assert limit_resp.json()["detail"]["code"] == "VIDEO_LIMIT_REACHED"

            # 5. Unknown conversation -> 404 RESOURCE_NOT_FOUND
            not_found = client.post(
                f"/api/v1/conversations/{uuid.uuid4()}/videos",
                json={"youtube_url": "https://youtu.be/vid00000007"},
            )
            assert not_found.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_create_chunks_preserves_timestamps_and_bounds() -> None:
    """VideoProcessingService groups segments into valid timestamped chunks."""
    service = VideoProcessingService(
        youtube_client=MagicMock(),
        embedding_client=MagicMock(),
        vector_store=MagicMock(),
        max_chunk_chars=25,
    )
    segments = [
        TranscriptSegment(text="  Hello   world  ", start=0.0, duration=2.5),
        TranscriptSegment(text="   ", start=2.5, duration=1.0),
        TranscriptSegment(text="Second sentence", start=3.5, duration=3.0),
        TranscriptSegment(text="Third part here", start=6.5, duration=2.0),
    ]

    chunks = service.create_chunks(segments)
    assert len(chunks) == 3
    assert chunks[0].chunk_index == 0
    assert chunks[0].content == "Hello world"
    assert chunks[0].start_time == 0.0
    assert chunks[0].end_time == 2.5

    assert chunks[1].chunk_index == 1
    assert chunks[1].content == "Second sentence"
    assert chunks[1].start_time == 3.5
    assert chunks[1].end_time == 6.5

    assert chunks[2].chunk_index == 2
    assert chunks[2].content == "Third part here"


def test_process_video_happy_path_and_skip(monkeypatch) -> None:
    """VideoProcessingService claims, processes, stores chunks, and marks video READY."""
    video_id = uuid.uuid4()
    video = Video(
        id=video_id,
        conversation_id=uuid.uuid4(),
        youtube_video_id="dQw4w9WgXcQ",
        status=VideoStatus.QUEUED.value,
    )

    yt_client = MagicMock()
    yt_client.fetch_metadata.return_value = ("Sample Title", "Sample Channel")
    yt_client.fetch_transcript.return_value = [
        TranscriptSegment(text="Segment one", start=0.0, duration=4.0),
        TranscriptSegment(text="Segment two", start=4.0, duration=5.0),
    ]

    emb_client = MagicMock()
    emb_client.embed_texts_sync.return_value = [[0.1, 0.2, 0.3]]

    vector_store = MagicMock()
    service = VideoProcessingService(
        youtube_client=yt_client,
        embedding_client=emb_client,
        vector_store=vector_store,
        max_chunk_chars=500,
    )

    session = MagicMock()
    monkeypatch.setattr(VideoProcessingService, "claim_video", staticmethod(lambda **_kw: video))

    result = service.process_video(session=session, video_id=video_id)
    assert result is True
    assert video.title == "Sample Title"
    assert video.channel_name == "Sample Channel"
    assert video.status == VideoStatus.READY.value
    assert video.error_message is None
    vector_store.replace_video_chunks.assert_called_once()
    session.commit.assert_called_once()

    # Duplicate delivery when claim_video returns None -> skipped cleanly
    monkeypatch.setattr(VideoProcessingService, "claim_video", staticmethod(lambda **_kw: None))
    assert service.process_video(session=session, video_id=video_id) is False


def test_process_video_permanent_error_raises() -> None:
    """PermanentProcessingError propagates so Celery task marks video FAILED without retry."""
    yt_client = MagicMock()
    yt_client.fetch_metadata.return_value = (None, None)
    yt_client.fetch_transcript.side_effect = PermanentProcessingError("Transcripts disabled")

    service = VideoProcessingService(
        youtube_client=yt_client,
        embedding_client=MagicMock(),
        vector_store=MagicMock(),
    )
    video = Video(
        id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        youtube_video_id="no_captions",
        status=VideoStatus.QUEUED.value,
    )
    service.claim_video = MagicMock(return_value=video)

    with pytest.raises(PermanentProcessingError):
        service.process_video(session=MagicMock(), video_id=video.id)


def test_youtube_client_returns_concise_errors_and_falls_back_to_non_english(monkeypatch) -> None:
    """YouTubeClient strips verbose library banners and falls back to non-English captions."""
    from youtube_transcript_api import NoTranscriptFound, TranscriptsDisabled

    fake_api = MagicMock()
    fake_api.fetch.side_effect = TranscriptsDisabled("vid1")
    monkeypatch.setattr("app.clients.youtube_client.YouTubeTranscriptApi", lambda: fake_api)

    yt = YouTubeClient()
    with pytest.raises(PermanentProcessingError) as disabled_exc:
        yt.fetch_transcript("vid1")
    assert str(disabled_exc.value) == "Captions are disabled for this video."

    # Fallback to first available language when English is missing
    fake_api.fetch.side_effect = NoTranscriptFound("vid2", ["en"], {})
    fallback_transcript = MagicMock()
    fallback_transcript.fetch.return_value = [{"text": "Namaste", "start": 0.0, "duration": 2.0}]
    fake_api.list.return_value = [fallback_transcript]

    segments = yt.fetch_transcript("vid2")
    assert len(segments) == 1
    assert segments[0].text == "Namaste"

    # Transient error message stays short
    from youtube_transcript_api import CouldNotRetrieveTranscript

    fake_api.fetch.side_effect = CouldNotRetrieveTranscript("vid3")
    with pytest.raises(TransientProcessingError) as transient_exc:
        yt.fetch_transcript("vid3")
    assert str(transient_exc.value) == "Could not retrieve transcript from YouTube."
