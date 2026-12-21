import logging

import httpx

from app.clients.youtube_client import PermanentProcessingError, TransientProcessingError
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingClient:
    """Client for OpenAI-compatible /embeddings API (sync for Celery, async for FastAPI)."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        expected_dimension: int | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.EMBEDDING_API_BASE_URL).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.EMBEDDING_API_KEY
        self.model = model or settings.EMBEDDING_MODEL
        self.expected_dimension = expected_dimension or settings.EMBEDDING_DIMENSION
        self.timeout_seconds = timeout_seconds

    def _validate_config(self) -> None:
        if not self.api_key:
            raise PermanentProcessingError("EMBEDDING_API_KEY is not configured.")

    def _parse_embeddings(self, data: dict) -> list[list[float]]:
        items = sorted(data["data"], key=lambda item: item["index"])
        vectors = [list(map(float, item["embedding"])) for item in items]
        for vector in vectors:
            if len(vector) != self.expected_dimension:
                raise PermanentProcessingError(
                    f"Embedding dimension mismatch: expected {self.expected_dimension}, "
                    f"got {len(vector)}."
                )
        return vectors

    def embed_texts_sync(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings synchronously for Celery background workers."""
        if not texts:
            return []
        self._validate_config()

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    f"{self.base_url}/embeddings",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={"model": self.model, "input": texts},
                )
        except httpx.HTTPError as exc:
            logger.warning("Embedding API request failed: %s", exc)
            raise TransientProcessingError(f"Embedding API request failed: {exc}") from exc

        if response.status_code == 429 or response.status_code >= 500:
            logger.warning("Embedding API rate-limited/unavailable (HTTP %d)", response.status_code)
            raise TransientProcessingError(
                f"Embedding API transient error HTTP {response.status_code}."
            )
        if response.status_code >= 400:
            logger.error(
                "Embedding API HTTP %d error body: %s",
                response.status_code,
                response.text[:500],
            )
            raise PermanentProcessingError(
                f"Embedding API rejected request (HTTP {response.status_code})."
            )

        vectors = self._parse_embeddings(response.json())
        logger.info(
            "Embedding API sync response (model=%s, vectors=%d, dim=%d)",
            self.model,
            len(vectors),
            len(vectors[0]) if vectors else 0,
        )
        return vectors

    async def embed_text_async(self, text: str) -> list[float]:
        """Generate a single embedding asynchronously for FastAPI question answering."""
        self._validate_config()

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "input": [text]},
            )
        if response.status_code >= 400:
            logger.error(
                "Embedding API async HTTP %d error body: %s",
                response.status_code,
                response.text[:500],
            )
        response.raise_for_status()
        vector = self._parse_embeddings(response.json())[0]
        logger.info("Embedding API async response (model=%s, dim=%d)", self.model, len(vector))
        return vector

