"""Portas: o que o núcleo do helpdesk precisa do mundo de fora, sem saber quem entrega."""

from datetime import date
from typing import Protocol

from .schemas import Ticket


class LLMGateway(Protocol):
    """Pede uma capacidade lógica (ex.: classify-ticket) ao AI Gateway.

    Quem escolhe provider e modelo físico é a infraestrutura, não a aplicação.
    Falhas de entrega chegam como errors.ModelUnavailable.
    """

    def complete(self, capability: str, task: str, content: str) -> str: ...


class TicketSource(Protocol):
    """Fonte dos tickets já abertos, usada pelo relatório de temas."""

    def in_period(self, start: date, end: date) -> list[Ticket]: ...
