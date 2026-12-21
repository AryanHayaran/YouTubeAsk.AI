import logging

import httpx
from fastapi import status

from app.core.config import get_settings
from app.core.exceptions import AppException

logger = logging.getLogger(__name__)


class LLMClient:
    """Async client for OpenAI-compatible /chat/completions API."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.LLM_API_BASE_URL).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.LLM_API_KEY
        self.model = model or settings.LLM_MODEL
        self.temperature = temperature if temperature is not None else settings.LLM_TEMPERATURE
        self.timeout_seconds = timeout_seconds

    async def generate_answer(self, messages: list[dict[str, str]]) -> str:
        """Generate an assistant completion asynchronously."""
        if not self.api_key:
            raise AppException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="LLM_PROVIDER_ERROR",
                message="LLM_API_KEY is not configured.",
            )

        payload: dict[str, object] = {
            "model": self.model,
            "messages": messages,
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            logger.error("LLM provider network error: %s", exc)
            raise AppException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="LLM_PROVIDER_ERROR",
                message="Failed to reach LLM provider.",
            ) from exc

        if response.status_code == 429:
            logger.warning("LLM provider rate-limited (HTTP 429)")
        elif response.status_code >= 400:
            logger.error(
                "LLM provider HTTP %d error body: %s",
                response.status_code,
                response.text[:500],
            )
        if response.status_code >= 400:
            raise AppException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="LLM_PROVIDER_ERROR",
                message=f"LLM provider returned HTTP {response.status_code}.",
            )

        data = response.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AppException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="LLM_PROVIDER_ERROR",
                message="Invalid response format from LLM provider.",
            ) from exc

        answer = str(content).strip()
        logger.info(
            "LLM response received (model=%s, chars=%d, preview=%r)",
            self.model,
            len(answer),
            answer[:200],
        )
        return answer
