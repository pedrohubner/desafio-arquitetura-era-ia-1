"""Portas: o que o núcleo do helpdesk precisa do mundo de fora, sem saber quem entrega."""

from collections.abc import AsyncIterator
from datetime import date
from typing import Protocol

from .schemas import Ticket


class LLMGateway(Protocol):
    """Pede uma capacidade lógica (ex.: classify-ticket) ao AI Gateway.

    Quem escolhe provider, modelo físico, retries e fallback é a infraestrutura, não a aplicação.
    `timeout` é o orçamento de latência de quem chama. Falhas chegam como errors.ModelUnavailable.
    """

    async def complete(self, capability: str, task: str, content: str, timeout: float) -> str: ...

    def stream(self, capability: str, task: str, content: str, timeout: float) -> AsyncIterator[str]:
        """Entrega o texto em trechos, à medida que é gerado."""
        ...


class TicketSource(Protocol):
    """Fonte dos tickets já abertos, usada pelo relatório de temas."""

    def in_period(self, start: date, end: date) -> list[Ticket]: ...
