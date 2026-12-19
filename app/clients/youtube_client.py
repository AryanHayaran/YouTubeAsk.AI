from dataclasses import dataclass

import httpx
from youtube_transcript_api import (
    CouldNotRetrieveTranscript,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
)


class PermanentProcessingError(Exception):
    """Non-retryable error during video metadata or transcript processing."""


class TransientProcessingError(Exception):
    """Retryable error (network/rate-limit/5xx) during video processing."""


@dataclass(frozen=True)
class TranscriptSegment:
    """Single caption segment returned by YouTube."""

    text: str
    start: float
    duration: float


class YouTubeClient:
    """Fetches YouTube video metadata and transcripts."""

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self._timeout = timeout_seconds

    def fetch_metadata(self, youtube_video_id: str) -> tuple[str | None, str | None]:
        """Fetch (title, channel_name) via YouTube oEmbed; returns (None, None) if missing."""
        url = "https://www.youtube.com/oembed"
        params = {
            "url": f"https://www.youtube.com/watch?v={youtube_video_id}",
            "format": "json",
        }
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise TransientProcessingError(f"Failed to reach YouTube oEmbed: {exc}") from exc

        if response.status_code in (400, 401, 403, 404):
            return None, None
        if response.status_code >= 500 or response.status_code == 429:
            raise TransientProcessingError(
                f"YouTube oEmbed returned HTTP {response.status_code}."
            )
        if response.status_code != 200:
            return None, None

        data = response.json()
        title = data.get("title")
        channel_name = data.get("author_name")
        return (
            str(title)[:500] if title else None,
            str(channel_name)[:255] if channel_name else None,
        )

    def fetch_transcript(self, youtube_video_id: str) -> list[TranscriptSegment]:
        """Fetch transcript segments for a YouTube video ID."""
        try:
            api = YouTubeTranscriptApi()
            fetched = api.fetch(youtube_video_id)
        except (TranscriptsDisabled, NoTranscriptFound, VideoUnavailable) as exc:
            raise PermanentProcessingError(f"Transcript unavailable: {exc}") from exc
        except CouldNotRetrieveTranscript as exc:
            raise TransientProcessingError(f"Could not retrieve transcript: {exc}") from exc
        except Exception as exc:
            raise TransientProcessingError(f"Unexpected transcript error: {exc}") from exc

        segments: list[TranscriptSegment] = []
        for item in fetched:
            text = getattr(item, "text", None)
            start = getattr(item, "start", None)
            duration = getattr(item, "duration", None)
            if text is None and isinstance(item, dict):
                text = item.get("text", "")
                start = item.get("start", 0.0)
                duration = item.get("duration", 0.0)
            segments.append(
                TranscriptSegment(
                    text=str(text or ""),
                    start=float(start or 0.0),
                    duration=float(duration or 0.0),
                )
            )

        if not segments:
            raise PermanentProcessingError("Video transcript is empty.")
        return segments
