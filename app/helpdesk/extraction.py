import json
import re

from .errors import InvalidModelOutput
from .ports import LLMGateway
from .schemas import OrderData, TicketInput

ORDER_FORMAT = re.compile(r"^#\d{6}$")


class OrderExtractor:
    """F4: síncrono. Alimenta automação sem revisão humana: sem fallback para modelo fraco (ADR 0005)."""

    def __init__(self, gateway: LLMGateway, capability: str, timeout: float):
        self._gateway = gateway
        self._capability = capability
        self._timeout = timeout

    async def extract(self, ticket: TicketInput) -> OrderData:
        answer = await self._gateway.complete(self._capability, "extract", ticket.text, self._timeout)
        data = _json_object(answer)
        order_number, product = data.get("order_number"), data.get("product")
        if order_number is not None and not (isinstance(order_number, str) and ORDER_FORMAT.match(order_number)):
            raise InvalidModelOutput("Número de pedido em formato inválido")
        if product is not None and not isinstance(product, str):
            raise InvalidModelOutput("Produto em formato inválido")
        return OrderData(ticket_id=ticket.ticket_id, order_number=order_number, product=product)


def _json_object(answer: str | None) -> dict:
    try:
        data = json.loads(answer or "")
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise InvalidModelOutput("Extração fora do formato esperado")
    return data
