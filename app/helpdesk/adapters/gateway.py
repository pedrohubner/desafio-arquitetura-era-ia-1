"""Único componente que conversa com o AI Gateway (API compatível com Chat Completions)."""

import openai

from ..errors import ModelUnavailable
from ..ports import LLMGateway


class GatewayClient(LLMGateway):
    def __init__(self, base_url: str, api_key: str, max_output_tokens: int):
        self._client = openai.OpenAI(base_url=f"{base_url}/v1", api_key=api_key)
        self._max_output_tokens = max_output_tokens

    def complete(self, capability: str, task: str, content: str) -> str:
        try:
            response = self._client.chat.completions.create(
                model=capability,
                max_tokens=self._max_output_tokens,
                messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
            )
        except openai.APIError as error:
            raise ModelUnavailable(f"A capacidade {capability} não respondeu: {error}") from error
        return response.choices[0].message.content
