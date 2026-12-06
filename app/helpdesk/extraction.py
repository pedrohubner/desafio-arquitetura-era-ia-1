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
        data = json.loads(answer)
        order_number = data.get("order_number")
        if order_number is not None and not ORDER_FORMAT.match(order_number):
            raise InvalidModelOutput("Número de pedido em formato inválido")
        return OrderData(ticket_id=ticket.ticket_id, order_number=order_number, product=data.get("product"))
