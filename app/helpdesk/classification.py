import json

from .errors import InvalidModelOutput
from .ports import LLMGateway
from .schemas import Classification, TicketInput

CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


class TicketClassifier:
    """F1: síncrono. O cliente espera a confirmação na tela; saída curta."""

    def __init__(self, gateway: LLMGateway, capability: str, timeout: float):
        self._gateway = gateway
        self._capability = capability
        self._timeout = timeout

    async def classify(self, ticket: TicketInput) -> Classification:
        answer = await self._gateway.complete(self._capability, "classify", ticket.text, self._timeout)
        data = _json_object(answer)
        if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
            raise InvalidModelOutput("Classificação fora dos valores permitidos")
        return Classification(ticket_id=ticket.ticket_id, category=data["category"], priority=data["priority"])


def _json_object(answer: str | None) -> dict:
    try:
        data = json.loads(answer or "")
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise InvalidModelOutput("Classificação fora dos valores permitidos")
    return data
