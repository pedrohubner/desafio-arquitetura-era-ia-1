"""Único componente que conversa com o AI Gateway (API compatível com Chat Completions)."""

from collections.abc import AsyncIterator

import openai

from ..errors import ModelUnavailable
from ..ports import LLMGateway


class GatewayClient(LLMGateway):
    def __init__(self, base_url: str, api_key: str, max_output_tokens: int):
        # max_retries=0: retry e fallback moram no gateway (ADR 0004). Retry aqui multiplicaria as tentativas.
        self._client = openai.AsyncOpenAI(base_url=f"{base_url}/v1", api_key=api_key, max_retries=0)
        self._max_output_tokens = max_output_tokens

    def _messages(self, task: str, content: str) -> list[dict]:
        return [{"role": "user", "content": f"TASK: {task}\n{content}"}]

    async def complete(self, capability: str, task: str, content: str, timeout: float) -> str:
        try:
            response = await self._client.chat.completions.create(
                model=capability,
                max_tokens=self._max_output_tokens,
                messages=self._messages(task, content),
                timeout=timeout,
            )
        except openai.APIError as error:
            raise ModelUnavailable(_reason(capability, error)) from error
        return response.choices[0].message.content

    async def stream(self, capability: str, task: str, content: str, timeout: float) -> AsyncIterator[str]:
        try:
            chunks = await self._client.chat.completions.create(
                model=capability,
                max_tokens=self._max_output_tokens,
                messages=self._messages(task, content),
                stream=True,
                timeout=timeout,
            )
            async for chunk in chunks:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except openai.APIError as error:
            raise ModelUnavailable(_reason(capability, error)) from error


def _reason(capability: str, error: openai.APIError) -> str:
    if isinstance(error, openai.APITimeoutError):
        return f"A capacidade {capability} excedeu o tempo limite"
    status = getattr(error, "status_code", None)
    return f"A capacidade {capability} não respondeu" + (f" (status {status} no gateway)" if status else "")
