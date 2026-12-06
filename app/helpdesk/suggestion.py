from collections.abc import AsyncIterator

from .ports import LLMGateway
from .schemas import TicketInput


class ReplySuggester:
    """F2: streaming. O atendente começa a ler e editar assim que o texto aparece; saída longa."""

    def __init__(self, gateway: LLMGateway, capability: str, timeout: float):
        self._gateway = gateway
        self._capability = capability
        self._timeout = timeout

    def suggest(self, ticket: TicketInput) -> AsyncIterator[str]:
        return self._gateway.stream(self._capability, "suggest", ticket.text, self._timeout)
