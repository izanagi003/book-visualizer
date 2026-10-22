import asyncio
from typing import TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel

from ..config import Settings

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


class LLMClient:
    """Thin wrapper around OpenAI structured outputs with a global concurrency limit."""

    def __init__(self, settings: Settings) -> None:
        if not settings.llm_configured:
            raise LLMError("Chưa cấu hình OPENAI_API_KEY trong file .env")
        self._settings = settings
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            max_retries=4,
            timeout=900,
        )
        self._semaphore = asyncio.Semaphore(settings.llm_max_concurrency)

    async def parse(self, *, instructions: str, input: str, schema: type[T]) -> T:
        extra: dict = {}
        if self._settings.openai_reasoning_effort:
            extra["reasoning"] = {"effort": self._settings.openai_reasoning_effort}
        async with self._semaphore:
            response = await self._client.responses.parse(
                model=self._settings.openai_model,
                instructions=instructions,
                input=input,
                text_format=schema,
                max_output_tokens=self._settings.llm_max_output_tokens,
                **extra,
            )
        parsed = response.output_parsed
        if parsed is None:
            reason = getattr(response.incomplete_details, "reason", None) or response.status
            raise LLMError(f"Model không trả về kết quả hợp lệ ({reason})")
        return parsed

    async def close(self) -> None:
        await self._client.close()
